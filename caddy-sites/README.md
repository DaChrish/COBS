# Zusätzliche Seiten für den Produktions-Caddy

Jede Datei `*.caddy` in diesem Ordner wird vom Caddy aus `docker-compose.prod.yml` eingelesen.
Die Dateien sind git-ignoriert, weil sie vom Server abhängen.

Für die Testinstanz aus `docker-compose.dev.yml`:

```sh
cp caddy-sites/dev.caddy.example caddy-sites/dev.caddy
# Domain in dev.caddy anpassen, dann:
docker compose -f docker-compose.prod.yml up -d caddy
```
