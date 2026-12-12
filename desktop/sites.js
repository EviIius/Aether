// Which addresses Aether's browser may open: the sites Jake lists in Settings › Websites.
// The same rules as server/app/browser/sites.py: HTTPS only (HTTP only on this Mac), no
// user names in addresses, a host listed exactly or as "*.example.gov" for its subdomains.
"use strict";

const LOCAL = new Set(["localhost", "127.0.0.1"]);
const LOOPBACK = new Set(["localhost", "127.0.0.1", "[::1]", "::1", "0.0.0.0"]);

function matches(site, host) {
  const name = host.toLowerCase().replace(/\.$/, "");
  const listed = String(site.host || "").toLowerCase();
  if (listed.startsWith("*.")) {
    const base = listed.slice(2);
    return name === base || name.endsWith("." + base);
  }
  return name === listed;
}

function parse(url) {
  try {
    return new URL(url);
  } catch {
    return null;
  }
}

/** True when the address is on a listed site. */
function allowed(url, sites) {
  const parts = parse(url);
  if (!parts || !parts.hostname || parts.username || parts.password) return false;
  const host = parts.hostname.toLowerCase();
  if (parts.protocol === "http:") {
    if (!LOCAL.has(host)) return false;
  } else if (parts.protocol !== "https:") {
    return false;
  }
  return (sites || []).some((site) => matches(site, host));
}

/** A request to this Mac itself (Aether, Ollama…) that no listed site asked for. */
function loopback(url, sites) {
  const parts = parse(url);
  if (!parts || !/^(https?|wss?):$/.test(parts.protocol)) return false;
  return LOOPBACK.has(parts.hostname.toLowerCase()) && !allowed(url.replace(/^ws/, "http"), sites);
}

function hostOf(url) {
  const parts = parse(url);
  return parts ? parts.hostname.toLowerCase() : "";
}

module.exports = { allowed, loopback, hostOf, matches };
