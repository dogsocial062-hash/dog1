<?php
/**
 * Kona instant-approval relay (SiteGround).
 *
 * Telegram calls this file the moment someone taps Approve or Skip. The relay
 *   1. checks the request really came from Telegram (secret header) and from your group,
 *   2. answers the tap right away so the button stops spinning,
 *   3. tells GitHub to run the "Approvals" workflow, which posts to Instagram.
 *
 * Settings live in kona-config.php (same folder). One-time setup: open
 *   https://YOUR-DOMAIN/PATH/telegram-relay.php?setup=YOUR_SETUP_KEY
 * Other actions: add &action=info (status) or &action=remove (go back to slow polling).
 */
require __DIR__ . '/kona-config.php';

function klog($msg) {
    // Small private log (kona-relay.log, blocked by .htaccess). Never writes secrets.
    @file_put_contents(__DIR__ . '/kona-relay.log', gmdate('Y-m-d H:i:s') . ' UTC ' . $msg . "\n", FILE_APPEND);
}

function reply($code, $text) {
    http_response_code($code);
    header('Content-Type: text/plain; charset=utf-8');
    echo $text;
    exit;
}

function http_json($url, $headers, $payload) {
    $ch = curl_init($url);
    curl_setopt_array($ch, [
        CURLOPT_POST => true,
        CURLOPT_POSTFIELDS => is_string($payload) ? $payload : http_build_query($payload),
        CURLOPT_HTTPHEADER => $headers,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_TIMEOUT => 20,
    ]);
    $body = curl_exec($ch);
    $code = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);
    return [$code, $body];
}

function tg($method, $data) {
    // The bot token is in the URL, so never print this URL anywhere.
    return http_json('https://api.telegram.org/bot' . KONA_BOT_TOKEN . '/' . $method, [], $data);
}

// ---------- one-time setup / maintenance (needs the setup key) ----------
if (isset($_GET['setup'])) {
    if (!hash_equals(KONA_SETUP_KEY, (string)$_GET['setup'])) {
        reply(403, 'Wrong setup key.');
    }
    $action = $_GET['action'] ?? 'install';
    if ($action === 'remove') {
        [$c, $b] = tg('deleteWebhook', []);
        reply(200, "Webhook removed (HTTP $c). The slow 2-hour polling works again.\n$b");
    }
    if ($action === 'log') {
        $f = __DIR__ . '/kona-relay.log';
        reply(200, is_file($f) ? implode("\n", array_slice(file($f, FILE_IGNORE_NEW_LINES), -40)) : 'No log yet: no tap has reached this file.');
    }
    if ($action === 'check') {
        [$c1, $b1] = tg('getMe', []);
        $ch = curl_init('https://api.github.com/repos/' . KONA_GITHUB_REPO . '/actions/workflows/approvals.yml');
        curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 20, CURLOPT_HTTPHEADER => [
            'Authorization: Bearer ' . KONA_GITHUB_TOKEN, 'Accept: application/vnd.github+json',
            'User-Agent: kona-relay', 'X-GitHub-Api-Version: 2022-11-28']]);
        curl_exec($ch); $gh = curl_getinfo($ch, CURLINFO_HTTP_CODE); curl_close($ch);
        reply(200, "Telegram bot token: " . ($c1 == 200 ? 'OK' : "PROBLEM (HTTP $c1)") . "\n"
            . "GitHub token can see the workflow: " . ($gh == 200 ? 'OK' : "PROBLEM (HTTP $gh)") . "\n"
            . "Chat id in config: " . KONA_CHAT_ID . "\n"
            . "PHP version: " . PHP_VERSION . "\n"
            . "Log writable: " . (is_writable(__DIR__) ? 'yes' : 'NO'));
    }
    if ($action === 'info') {
        [$c, $b] = tg('getWebhookInfo', []);
        reply(200, "HTTP $c\n$b");
    }
    $scheme = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off') ? 'https' : 'http';
    $self = $scheme . '://' . $_SERVER['HTTP_HOST'] . strtok($_SERVER['REQUEST_URI'], '?');
    if ($scheme !== 'https') {
        reply(400, 'Open this page with https:// (Telegram only accepts secure addresses).');
    }
    [$c, $b] = tg('setWebhook', [
        'url' => $self,
        'secret_token' => KONA_WEBHOOK_SECRET,
        'allowed_updates' => json_encode(['callback_query']),
        'max_connections' => 5,
    ]);
    reply(200, "Telegram answered HTTP $c:\n$b\n\nWebhook address: $self");
}

// ---------- normal operation: a tap forwarded by Telegram ----------
if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    reply(200, 'Kona relay is running.');
}
$sent = $_SERVER['HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN'] ?? ($_GET['k'] ?? '');
if (!hash_equals(KONA_WEBHOOK_SECRET, (string)$sent)) {
    klog('rejected: secret missing or wrong (header present: ' . (isset($_SERVER['HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN']) ? 'yes' : 'no') . ')');
    reply(403, 'Forbidden.');
}
klog('hit from Telegram');
$update = json_decode(file_get_contents('php://input'), true);
$cb = $update['callback_query'] ?? null;
if (!$cb || empty($cb['data']) || !preg_match('/^(approve|skip):\d{4}-\d{2}-\d{2}$/', $cb['data'])) {
    klog('ignored: not an approve/skip tap');
    reply(200, 'Ignored.');
}
$chat = (string)($cb['message']['chat']['id'] ?? '');
if ($chat !== (string)KONA_CHAT_ID) {
    klog('ignored: tap came from chat ' . $chat . ' but config expects ' . KONA_CHAT_ID);
    reply(200, 'Ignored (other chat).');
}

// 1) Stop the button spinner right away.
$approve = strpos($cb['data'], 'approve:') === 0;
tg('answerCallbackQuery', [
    'callback_query_id' => $cb['id'],
    'text' => $approve ? 'Approved. Posting in about a minute...' : 'Skipping today...',
]);

// 2) Start the GitHub workflow with just the fields it needs.
$compact = json_encode([
    'update_id' => $update['update_id'] ?? 0,
    'callback_query' => [
        'id' => $cb['id'],
        'data' => $cb['data'],
        'from' => ['first_name' => $cb['from']['first_name'] ?? 'Someone'],
        'message' => [
            'message_id' => $cb['message']['message_id'] ?? 0,
            'chat' => ['id' => $cb['message']['chat']['id']],
        ],
    ],
]);
$url = 'https://api.github.com/repos/' . KONA_GITHUB_REPO . '/actions/workflows/approvals.yml/dispatches';
[$code, $body] = http_json($url, [
    'Authorization: Bearer ' . KONA_GITHUB_TOKEN,
    'Accept: application/vnd.github+json',
    'X-GitHub-Api-Version: 2022-11-28',
    'User-Agent: kona-relay',
    'Content-Type: application/json',
], json_encode(['ref' => 'main', 'inputs' => ['update' => $compact]]));

klog('GitHub dispatch HTTP ' . $code . ' for ' . $cb['data']);
if ($code !== 204) {
    error_log("kona-relay: GitHub dispatch failed HTTP $code");
    tg('sendMessage', [
        'chat_id' => KONA_CHAT_ID,
        'text' => "The relay could not start the publisher (GitHub HTTP $code). Your tap was NOT processed. "
                . "The GitHub token may have expired. Tell Brandon.",
    ]);
}
reply(200, 'OK');
