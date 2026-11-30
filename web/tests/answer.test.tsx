import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { Answer } from "@/components/Answer";

const A = "3f2b1c9e-8d4a-4f6b-9c2e-1a2b3c4d5e01";
const citation = { chunk_id: A, document_id: null, document_title: "Runbook", heading: "Pool", kind: "document" };

const html = (answer: string) => renderToStaticMarkup(<Answer answer={answer} citations={[citation]} />);

describe("Answer", () => {
  it("renders paragraphs, lists, bold, code and code blocks", () => {
    const out = html("Intro **bold** and `code`.\n\n- one\n- two\n\n1. first\n\n```\nkubectl get pods\n```");
    expect(out).toContain("<p><span>Intro <strong>bold</strong> and <code>code</code>.</span></p>");
    expect(out).toContain("<ul><li><span>one</span></li><li><span>two</span></li></ul>");
    expect(out).toContain("<ol><li><span>first</span></li></ol>");
    expect(out).toContain("<pre><code>kubectl get pods</code></pre>");
  });

  it("links citations to their numbered source", () => {
    const out = html(`Use the runbook [c:${A}].`);
    expect(out).toContain('<a href="#source-1" class="cite" aria-label="Source 1" data-cite="1">1</a>');
    expect(out).toContain('id="source-1"');
    expect(out).toContain("<strong>Runbook</strong>");
    expect(out).not.toContain("[c:");
  });

  it("escapes HTML in answers: text, never markup", () => {
    const out = html('Run <img src=x onerror="alert(1)"> <script>alert(1)</script>');
    expect(out).not.toContain("<img");
    expect(out).not.toContain("<script");
    expect(out).toContain("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;");
  });
});
