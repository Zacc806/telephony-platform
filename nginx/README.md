# nginx TLS reverse proxy

nginx terminates TLS and is the only service exposed to the public network;
the FastAPI app, Postgres and Redis are bound to loopback / the Docker network
only.

## Provide certificates

Place your certificate and private key in `nginx/certs/`:

- `nginx/certs/fullchain.pem`
- `nginx/certs/privkey.pem`

These files are gitignored — never commit private keys.

### Production (Let's Encrypt)

Obtain certs on the host (e.g. with certbot) and copy/symlink them in, or mount
the certbot live directory into `nginx/certs`. Reload nginx after renewal:

```bash
docker compose exec nginx nginx -s reload
```

### Local / staging (self-signed)

```bash
mkdir -p nginx/certs
openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
  -keyout nginx/certs/privkey.pem \
  -out   nginx/certs/fullchain.pem \
  -subj "/CN=localhost"
```
