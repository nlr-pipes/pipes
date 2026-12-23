# Network: DNS, TLS, Reverse Proxy, Health Checks

[← Deployment overview](./README.md)

Everything between your users and the PIPES app: the host name, the TLS certificate, the reverse
proxy or load balancer, and health checks.

| | |
|---|---|
| **Required** | Yes |
| **Your options** | Any reverse proxy or load balancer that supports TLS, WebSockets, and forwarded headers: nginx, Apache HTTP Server, Traefik, HAProxy, Caddy, or a cloud load balancer. An nginx example is provided. Plus your own DNS name and certificate. |

---

## What you need

| Item | Notes |
|------|-------|
| **DNS name** | For example `pipes.example.org`, pointing at your load balancer or proxy |
| **TLS certificate** | From your organization's CA, a cloud certificate service, or Let's Encrypt (`certbot --nginx -d pipes.example.org`). TLS 1.2 or later. |
| **Reverse proxy** | Required. See the four rules below. |
| **Firewall** | Inbound `443`, plus `80` for the HTTPS redirect and ACME challenges. The app's port `8000` stays private. |

---

## Reverse proxy rules

The production settings depend on the proxy. All four rules are required:

| Rule | Why |
|------|-----|
| **Send `X-Forwarded-Proto`** | PIPES trusts this header to detect HTTPS. Without it, every request redirects back to HTTPS in a loop. |
| **Pass the original `Host`** | The app rejects any host name not in `DJANGO_ALLOWED_HOSTS` with `400 Bad Request`. |
| **Serve `/static/` from disk** | Production Django doesn't serve static files. The app writes them to `/static` at start-up, and the proxy must serve that directory. |
| **Proxy WebSockets on `/ws/`** | The AI assistant streams responses over `/ws/chatbot/`. That needs the `Upgrade`/`Connection` headers and a long read timeout. |

Uploads can be large (config files, documents, images), so allow request bodies up to about
100 MB.

---

## Choosing a reverse proxy

Any proxy works if it can follow the four rules above. How the common choices compare:

| Proxy | TLS, headers, WebSockets | Serves `/static/` itself | Notes |
|-------|--------------------------|--------------------------|-------|
| **nginx** | Yes | Yes | Example configuration below |
| **Apache HTTP Server** | Yes, with `mod_proxy`, `mod_proxy_http`, `mod_proxy_wstunnel`, and `mod_headers` | Yes (`Alias /static/ /static/`) | Set `RequestHeader set X-Forwarded-Proto "https"` and `ProxyPreserveHost On` |
| **Caddy** | Yes, with automatic certificates | Yes (`file_server`) | Sends `X-Forwarded-Proto` and passes WebSockets by default |
| **Traefik** | Yes, with automatic certificates | No | Pair it with a small web server (e.g. nginx) that serves `/static/` |
| **HAProxy** | Yes | No | Pair it with a small web server that serves `/static/` |
| **Cloud load balancer** (AWS ALB, Azure Application Gateway, Kubernetes Ingress) | Yes | No | See [Using a cloud load balancer instead](#using-a-cloud-load-balancer-instead) |

If you run a proxy that can't serve files, the simplest setup is a small nginx next to the app
that serves `/static/` and proxies everything else, with your main proxy in front of it.

---

## nginx configuration

The same file works on both hosts. Only the `upstream` address differs:

- **Containers:** `server app:8000;` (the app service name), with the static volume mounted at
  `/static` in the nginx container. See [host/container.md](./host/container.md).
- **Linux server:** `server 127.0.0.1:8000;`. See [host/server.md](./host/server.md).

```nginx
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}

upstream pipes_app {
    server app:8000;              # Linux server: 127.0.0.1:8000
}

server {
    listen 80;
    server_name pipes.example.org;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    http2 on;
    server_name pipes.example.org;

    ssl_certificate     /etc/nginx/certs/fullchain.pem;
    ssl_certificate_key /etc/nginx/certs/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;

    client_max_body_size 100M;
    server_tokens off;

    # Static files. Names are content-hashed (ManifestStaticFilesStorage), so long caching is safe.
    location /static/ {
        alias /static/;
        expires 30d;
        add_header Cache-Control "public, immutable";
        access_log off;
    }

    # AI assistant WebSocket
    location /ws/ {
        proxy_pass http://pipes_app;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 3600s;
    }

    location / {
        proxy_pass http://pipes_app;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
    }
}
```

**Restricting the admin areas (optional).** If your policy requires it, limit `/djangoadmin/` and
`/wagtailadmin/` to trusted networks with `allow`/`deny` in their own `location` blocks.

### Using a cloud load balancer instead

A cloud load balancer (AWS ALB, Azure Application Gateway, a GCP load balancer, or a Kubernetes
Ingress) can terminate TLS and forward to the app. You still need something to serve `/static/`.
In practice that means an nginx sidecar next to the app that serves `/static/` and proxies the
rest ([host/container.md](./host/container.md)). Also:

- WebSocket support must be on. Most cloud load balancers support it by default.
- Raise the idle timeout to several minutes. The AWS ALB default of 60 s can cut long assistant
  responses.
- Sticky sessions aren't needed.

---

## Health checks

`GET /health/` returns `200 {"status": "ok"}` when the app is running and can reach the
database, and `503` with the error otherwise. It needs no authentication. Use it for
load-balancer target health, container readiness and liveness probes, and uptime monitoring.
Allow about 120 s for start-up, because migrations run first on container hosts.

`/health/` is answered by `HealthCheckMiddleware`, before Django's host check and the HTTPS redirect. A probe
therefore works whatever `Host` it sends (an AWS ALB sends the target's private IP, a container check sends
`localhost:8000`) and over plain HTTP, with no `DJANGO_ALLOWED_HOSTS` entry and no `SECURE_REDIRECT_EXEMPT`
for it. Only `GET` and `HEAD` on exactly `/health/` (or `/health`) are served this way; every other path, including `/`,
still answers `400 Bad Request` for a host that is not in `DJANGO_ALLOWED_HOSTS` and redirects plain HTTP to
HTTPS, so **point every probe at `/health/`**, not `/`.

On AWS ECS: set the target group's health check path to `/health/` (success code `200`), and, if the task
definition has a container health check, have it request `http://localhost:8000/health/`.

Kubernetes probe example:

```yaml
readinessProbe:
  httpGet:
    path: /health/
    port: 8000
    httpHeaders:
  initialDelaySeconds: 30
  periodSeconds: 10
  failureThreshold: 12
```

---

## HTTPS and security headers

These come from [secrets.md](./secrets.md). Review them before go-live:

| Variable | Default | Recommendation |
|----------|---------|----------------|
| `DJANGO_SECURE_SSL_REDIRECT` | `1` | Keep `1` |
| `DJANGO_SECURE_HSTS_SECONDS` | `63072000` (2 years) | Use `3600` until HTTPS is confirmed working, then raise it |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | `1` | `0` unless **every** subdomain of the PIPES host serves HTTPS |
| `DJANGO_SECURE_HSTS_PRELOAD` | `1` | `0` unless you intend to submit the domain to browser preload lists |
| `SECURE_REDIRECT_EXEMPT` | empty | Other paths that must answer plain HTTP; `/health/` needs no entry |

---

## Troubleshooting

| Symptom | Cause |
|---------|-------|
| Pages render without styling | `/static/` isn't served, or the proxy can't see the `/static` directory |
| Endless redirect loop | `X-Forwarded-Proto` isn't sent |
| `400 Bad Request` everywhere | The host name is missing from `DJANGO_ALLOWED_HOSTS`, or the proxy doesn't pass `Host` |
| `400 Bad Request` in the log for a probe | The log line `Host not allowed: GET <path> Host=... from <ip>` names the path and `Host` of the request. Point the probe at `/health/` (served for any `Host`); do not add the probe's host to `DJANGO_ALLOWED_HOSTS` |
| `403 CSRF verification failed` on forms | `CSRF_TRUSTED_ORIGINS` is missing `https://<host>` |
| The AI assistant never answers | `/ws/` isn't proxied with upgrade headers, or the idle timeout is too short |
| `413 Request Entity Too Large` | Raise `client_max_body_size` or the load balancer's body limit |
