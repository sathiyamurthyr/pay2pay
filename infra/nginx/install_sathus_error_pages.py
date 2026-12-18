#!/usr/bin/env python3
"""
Builds and installs Sathus Technology static Nginx error recovery pages (502, 503, 504 HTML & JSON)
and safely wires `proxy_intercept_errors on;` + `error_page 502/503/504` across all Nginx vhost configs
without exposing upstream details or disrupting existing `/api/`, `/_next/`, TLS, or security rules.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

STATUS_META = {
    502: ("Bad Gateway", "BAD_GATEWAY"),
    503: ("Service Unavailable", "SERVICE_UNAVAILABLE"),
    504: ("Gateway Timeout", "GATEWAY_TIMEOUT"),
}


def build_static_bundle(template_path: Path, logo_path: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    tmpl = template_path.read_text(encoding="utf-8")
    shutil.copy2(logo_path, out_dir / "logo.svg")

    for code, (label, err_code) in STATUS_META.items():
        rendered = (
            tmpl.replace("__HTTP_STATUS__", str(code))
            .replace("__HTTP_LABEL__", label)
        )
        (out_dir / f"{code}.html").write_text(rendered, encoding="utf-8")
        (out_dir / f"api-{code}.json").write_text(
            json.dumps(
                {
                    "success": False,
                    "code": err_code,
                    "category": "SERVER",
                    "http_status": code,
                    "message": "Our services are temporarily unavailable. Please wait while we restore your connection.",
                }
            )
            + "\n",
            encoding="utf-8",
        )


def patch_nginx_vhost_text(src: str) -> str:
    """
    Idempotently adds:
    - `include /etc/nginx/snippets/sathus-error-pages.conf;` to every `server { ... }` block containing `proxy_pass`
    - `proxy_intercept_errors on;` to `proxy_pass` locations (keeping 404 fallback intact where present)
    - JSON 502/503/504 error_page overrides inside `location /api/` blocks
    """
    lines = src.splitlines()
    out: list[str] = []
    brace_depth = 0
    in_server_443 = False
    server_start_depth = 0
    server_has_snippet = False
    in_location = False
    loc_depth = 0
    loc_path = ""
    loc_lines: list[str] = []

    def flush_location(buf: list[str], path_str: str) -> list[str]:
        joined = "\n".join(buf)
        if "proxy_pass" not in joined:
            return buf

        has_intercept = "proxy_intercept_errors" in joined
        is_api = path_str.startswith("/api")
        has_api_err = "/__sathus_error__/api-" in joined
        has_404_err = "error_page 404" in joined
        has_5xx_err = "/__sathus_error__/502.html" in joined

        indent = "        "
        extras: list[str] = []
        if not has_intercept:
            extras.append(f"{indent}proxy_intercept_errors on;")
        if is_api and not has_api_err:
            extras.append(f"{indent}error_page 502 /__sathus_error__/api-502.json;")
            extras.append(f"{indent}error_page 503 /__sathus_error__/api-503.json;")
            extras.append(f"{indent}error_page 504 /__sathus_error__/api-504.json;")
        elif (not is_api) and has_404_err and not has_5xx_err:
            extras.append(f"{indent}error_page 502 /__sathus_error__/502.html;")
            extras.append(f"{indent}error_page 503 /__sathus_error__/503.html;")
            extras.append(f"{indent}error_page 504 /__sathus_error__/504.html;")

        if not extras:
            return buf

        new_buf: list[str] = []
        inserted = False
        for ln in buf:
            new_buf.append(ln)
            if (not inserted) and "proxy_pass" in ln:
                new_buf.extend(extras)
                inserted = True
        return new_buf

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("#"):
            if in_location:
                loc_lines.append(line)
            else:
                out.append(line)
            i += 1
            continue

        opens = stripped.count("{")
        closes = stripped.count("}")

        if not in_server_443 and re.match(r"^server\s*\{$", stripped):
            # Look ahead to see if this server block has proxy_pass (e.g. TLS or proxy server block)
            lookahead_depth = 1
            j = i + 1
            has_proxy = False
            while j < len(lines) and lookahead_depth > 0:
                s = lines[j].strip()
                if not s.startswith("#"):
                    if "proxy_pass" in s:
                        has_proxy = True
                    lookahead_depth += s.count("{") - s.count("}")
                j += 1
            if has_proxy:
                in_server_443 = True
                server_start_depth = brace_depth + 1
                server_has_snippet = any(
                    "sathus-error-pages.conf" in lines[k] for k in range(i + 1, j)
                )

        if in_server_443 and not in_location and stripped.startswith("location ") and "{" in stripped:
            if "proxy_intercept_errors" not in stripped and "/__sathus_error__" not in stripped:
                in_location = True
                loc_depth = brace_depth + opens - closes
                m_loc = re.match(r"^location\s+(?:[=~*^\s]+)?([^\s{]+)", stripped)
                loc_path = m_loc.group(1) if m_loc else "/"
                loc_lines = [line]
                brace_depth += opens - closes
                if loc_depth < brace_depth + (closes - opens) + 1:
                    pass
                if brace_depth == server_start_depth:
                    # single-line location
                    out.extend(flush_location(loc_lines, loc_path))
                    in_location = False
                    loc_lines = []
                i += 1
                continue

        if in_location:
            loc_lines.append(line)
            brace_depth += opens - closes
            if brace_depth <= server_start_depth:
                out.extend(flush_location(loc_lines, loc_path))
                in_location = False
                loc_lines = []
            i += 1
            continue

        out.append(line)
        brace_depth += opens - closes

        if in_server_443 and not server_has_snippet and brace_depth == server_start_depth:
            if re.match(r"^server\s*\{$", stripped):
                out.append("    include /etc/nginx/snippets/sathus-error-pages.conf;")
                server_has_snippet = True

        if in_server_443 and brace_depth < server_start_depth:
            in_server_443 = False
            server_has_snippet = False

        i += 1

    return "\n".join(out) + "\n"


def main() -> None:
    here = Path(__file__).resolve().parent
    template_path = here / "recovery.template.html"
    logo_path = here / "logo.svg"
    if not logo_path.exists():
        repo_logo = here.parents[1] / "frontend" / "public" / "branding" / "logo.svg"
        if repo_logo.exists():
            logo_path = repo_logo

    www_dir = Path(os.getenv("SATHUS_ERROR_WWW_DIR", "/var/www/sathus-error"))
    build_static_bundle(template_path, logo_path, www_dir)
    print(f"Installed static recovery assets in {www_dir}")

    snippet_dst = Path("/etc/nginx/snippets/sathus-error-pages.conf")
    if Path("/etc/nginx/snippets").exists():
        shutil.copy2(here / "sathus-error-pages.conf", snippet_dst)
        print(f"Installed Nginx snippet at {snippet_dst}")

        sites_dir = Path("/etc/nginx/sites-available")
        target_names = [
            "near4you.conf",
            "admin_near4you.conf",
            "api_near4you.conf",
            "sales_near4you.conf",
            "superadmin_near4you.conf",
            "pay2pay.conf",
            "smspay.conf",
        ]
        backups: list[tuple[Path, str]] = []
        for name in target_names:
            p = sites_dir / name
            if p.exists():
                orig = p.read_text(encoding="utf-8")
                backups.append((p, orig))
                patched = patch_nginx_vhost_text(orig)
                p.write_text(patched, encoding="utf-8")
                print(f"Patched {p}")

        test_res = subprocess.run(["nginx", "-t"], capture_output=True, text=True)
        if test_res.returncode != 0:
            print("nginx -t FAILED, restoring backups:\n" + test_res.stderr)
            for p, orig in backups:
                p.write_text(orig, encoding="utf-8")
            raise SystemExit(1)

        subprocess.run(["systemctl", "reload", "nginx"], check=True)
        print("nginx -t OK & nginx reloaded cleanly")


if __name__ == "__main__":
    main()
