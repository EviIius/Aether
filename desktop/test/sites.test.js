"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { allowed, loopback } = require("../sites.js");

const sites = [
  { host: "forms.example.gov", start: "https://forms.example.gov/" },
  { host: "*.httpbin.org", start: "https://httpbin.org/forms/post" },
  { host: "127.0.0.1", start: "http://127.0.0.1:18080/pages/form.html" },
];

test("listed hosts over HTTPS only", () => {
  assert.equal(allowed("https://forms.example.gov/apply", sites), true);
  assert.equal(allowed("http://forms.example.gov/apply", sites), false);
  assert.equal(allowed("https://evil.example.gov/", sites), false);
  assert.equal(allowed("https://forms.example.gov.evil.net/", sites), false);
  assert.equal(allowed("https://user:pw@forms.example.gov/", sites), false);
  assert.equal(allowed("javascript:alert(1)", sites), false);
  assert.equal(allowed("not a url", sites), false);
});

test("*.domain covers the domain and its subdomains", () => {
  assert.equal(allowed("https://httpbin.org/forms/post", sites), true);
  assert.equal(allowed("https://www.httpbin.org/", sites), true);
  assert.equal(allowed("https://nothttpbin.org/", sites), false);
});

test("this Mac only when listed, and only over HTTP or HTTPS", () => {
  assert.equal(allowed("http://127.0.0.1:18080/pages/form.html", sites), true);
  assert.equal(allowed("http://localhost:8787/", sites), false);
  assert.equal(loopback("http://localhost:8787/api/settings", sites), true);
  assert.equal(loopback("http://127.0.0.1:11434/api/chat", sites), false); // listed above
  assert.equal(loopback("http://127.0.0.1:11434/api/chat", sites.slice(0, 2)), true);
  assert.equal(loopback("ws://localhost:9222/devtools", sites), true);
  assert.equal(loopback("https://forms.example.gov/", sites), false);
});
