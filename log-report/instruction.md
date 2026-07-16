A web-server access log is waiting at `/app/access.log` in your working directory. Every line is a standard Apache/Nginx "common log format" request, for example:

```
192.168.0.1 - - [16/Jun/2026:10:00:01 +0000] "GET /index.html HTTP/1.1" 200 1024
```

Parse that log and write a summary to `/app/report.json`. The file must be a single JSON object (UTF-8) with exactly these three keys:

- `total_requests` (integer): the number of non-empty log lines — one request per line.
- `unique_ips` (integer): the count of distinct client IP addresses, where the client IP is the first whitespace-separated field on each line.
- `top_path` (string): the request target (the path in the request line, e.g. `/index.html`) that appears most often across all requests.

Success criteria:

1. `/app/report.json` exists and contains a single valid JSON object.
2. `total_requests` equals the number of requests in the log.
3. `unique_ips` equals the number of distinct client IP addresses.
4. `top_path` equals the most frequently requested path.
