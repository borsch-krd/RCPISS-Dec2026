<?php
$page = $_GET['page'] ?? null;
?>
<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Библиотека «Знание»</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Roboto:wght@400;500;700&display=swap" rel="stylesheet">
  <style>
    body {
      margin: 0;
      min-height: 100vh;
      background: #f4ead7;
      color: #4a3b28;
      font-family: 'Roboto', Arial, sans-serif;
      display: flex;
      flex-direction: column;
      align-items: center;
    }
    .wrap { width: 640px; max-width: 92vw; margin-top: 48px; }
    h1 { color: #6b4f2a; border-bottom: 3px double #b99a6b; padding-bottom: 12px; }
    nav { margin: 20px 0; }
    nav a {
      display: inline-block;
      margin-right: 12px;
      padding: 8px 16px;
      background: #e6d8bd;
      border: 1px solid #b99a6b;
      border-radius: 6px;
      color: #6b4f2a;
      text-decoration: none;
    }
    nav a:hover { background: #d9c7a3; }
    .content {
      background: #fffdf6;
      border: 1px solid #d9c7a3;
      border-radius: 8px;
      padding: 24px;
      box-shadow: 0 2px 8px rgba(0,0,0,.06);
      line-height: 1.6;
    }
    .notfound { color: #a33; }
    .content h3 { color: #6b4f2a; margin: 22px 0 6px; }
    .content h4 { color: #7a5c34; margin: 16px 0 4px; }
    .content ul, .content ol { padding-left: 22px; }
    .content li { margin: 4px 0; }
    .content .entry { padding: 8px 0; border-bottom: 1px dashed #e2d3b8; }
    .content .entry:last-child { border-bottom: none; }
    .content .entry p { margin: 6px 0; }
    .recipe-meta { color: #8a7550; font-size: 13px; }
    .content .fact {
      margin: 10px 0 4px;
      padding: 10px 14px;
      background: #f6ecd8;
      border-left: 4px solid #b99a6b;
      border-radius: 6px;
      font-size: 14px;
    }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>📚 Библиотека «Знание»</h1>
    <nav>
      <a href="?page=about.php">О библиотеке</a>
      <a href="?page=history.php">История</a>
      <a href="?page=recipes.php">Рецепты</a>
      <a href="?page=encyclopedia.php">Энциклопедия</a>
    </nav>
<?php
if ($page !== null) {
    // УЯЗВИМОСТЬ: наивная фильтрация — str_replace("../", "") вырезает "../",
    // но не мешает обходу: "....//" после замены превращается в "../".
    $page = str_replace("../", "", $page);
    $file = __DIR__ . '/pages/' . $page;
    echo '<div class="content">';
    if (is_file($file)) {
        include $file;
    } else {
        echo '<span class="notfound">Страница «' . htmlspecialchars($page) . '» не найдена.</span>';
    }
    echo '</div>';
} else {
    echo '<div class="content">Добро пожаловать! В архиве есть страницы, доступные через параметр <code>?page=</code>.</div>';
}
?>
  </div>
</body>
</html>
