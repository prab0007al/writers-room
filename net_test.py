import time, httpx, ssl, socket

host = "generativelanguage.googleapis.com"

print("--- raw TLS handshake x5 ---")
for i in range(5):
    t0 = time.time()
    try:
        with socket.create_connection((host, 443), timeout=10) as s:
            with ssl.create_default_context().wrap_socket(s, server_hostname=host):
                print(f"{i}: ok {time.time() - t0:.1f}s")
    except Exception as e:
        print(f"{i}: FAIL {type(e).__name__} {time.time() - t0:.1f}s")

print("--- httpx GET x3 ---")
for i in range(3):
    t0 = time.time()
    try:
        r = httpx.get(f"https://{host}/", timeout=15)
        print(f"{i}: status {r.status_code} {time.time() - t0:.1f}s")
    except Exception as e:
        print(f"{i}: FAIL {type(e).__name__} {time.time() - t0:.1f}s")