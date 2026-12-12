from flask import Flask

app = Flask(__name__)


@app.get("/")
def index():
    return """<!doctype html>
<html lang="ru">
<head><meta charset="utf-8"><title>Практическая работа № 13</title></head>
<body>
  <h1>Flask и Nginx</h1>
  <p>Практическая работа № 13</p>
  <p>Yaroslav Kivaev, PRVIS</p>
</body>
</html>
"""


@app.get("/healthz")
def health():
    return {"status": "ok", "lab": 13}
