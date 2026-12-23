import { describe, expect, it } from "vitest";
import { renderMarkdown } from "./markdown";

describe("renderMarkdown", () => {
  it("renders basic markdown", () => {
    const html = renderMarkdown("# Title\n\n- one\n- **two**");
    expect(html).toContain("<h1");
    expect(html).toContain("<strong>two</strong>");
  });

  it("strips script tags and inline event handlers", () => {
    const html = renderMarkdown('Hello <script>alert(1)</script><img src=x onerror="alert(2)"> <b onclick="x()">bold</b>');
    expect(html).not.toMatch(/<script/i);
    expect(html).not.toMatch(/onerror|onclick/i);
    expect(html).not.toMatch(/<img/i);
  });

  it("removes javascript: links but keeps safe links with rel=noopener", () => {
    const html = renderMarkdown("[bad](javascript:alert(1)) [good](https://example.com)");
    expect(html).not.toMatch(/javascript:/i);
    expect(html).toContain('href="https://example.com"');
    expect(html).toMatch(/rel="noopener[^"]*"/);
  });

  it("drops iframes and style tags", () => {
    const html = renderMarkdown("<iframe src='https://x'></iframe><style>body{}</style>text");
    expect(html).not.toMatch(/<iframe|<style/i);
    expect(html).toContain("text");
  });
});
