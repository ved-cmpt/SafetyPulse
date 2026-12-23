import { inflateRawSync } from "node:zlib";

/** Unzip an .xlsx in memory (stored and deflated entries, located through the central directory). */
function unzip(buf: Buffer): Map<string, string> {
  const files = new Map<string, string>();
  const end = buf.lastIndexOf(Buffer.from([0x50, 0x4b, 0x05, 0x06]));
  let at = buf.readUInt32LE(end + 16);
  for (let i = buf.readUInt16LE(end + 10); i > 0; i--) {
    const method = buf.readUInt16LE(at + 10);
    const size = buf.readUInt32LE(at + 20);
    const nameLen = buf.readUInt16LE(at + 28);
    const local = buf.readUInt32LE(at + 42);
    const name = buf.toString("utf8", at + 46, at + 46 + nameLen);
    const start = local + 30 + buf.readUInt16LE(local + 26) + buf.readUInt16LE(local + 28);
    const data = buf.subarray(start, start + size);
    files.set(name, (method === 8 ? inflateRawSync(data) : data).toString("utf8"));
    at += 46 + nameLen + buf.readUInt16LE(at + 30) + buf.readUInt16LE(at + 32);
  }
  return files;
}

const decode = (s: string) => s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#(\d+);/g, (_, n: string) => String.fromCharCode(Number(n))).replace(/&amp;/g, "&");
const texts = (xml: string) => [...xml.matchAll(/<t(?: [^>]*)?>([^<]*)<\/t>/g)].map((m) => decode(m[1])).join("");

/** Read every worksheet as rows of cells keyed by column letter. */
export function readWorkbook(buf: Buffer): Map<string, Array<Record<string, string>>> {
  const files = unzip(buf);
  const shared = [...(files.get("xl/sharedStrings.xml") ?? "").matchAll(/<si>(.*?)<\/si>/gs)].map((m) => texts(m[1]));
  const targets = new Map([...files.get("xl/_rels/workbook.xml.rels")!.matchAll(/<Relationship [^>]*>/g)].map((m) => [/ Id="([^"]+)"/.exec(m[0])![1], / Target="([^"]+)"/.exec(m[0])![1]]));
  const sheets = new Map<string, Array<Record<string, string>>>();
  for (const m of files.get("xl/workbook.xml")!.matchAll(/<sheet [^>]*>/g)) {
    const target = targets.get(/ r:id="([^"]+)"/.exec(m[0])![1])!;
    const xml = files.get(target.startsWith("/") ? target.slice(1) : `xl/${target}`)!;
    const rows = [...xml.matchAll(/<row [^>]*?(?:\/>|>(.*?)<\/row>)/gs)].map((r) => {
      const cells: Record<string, string> = {};
      for (const c of (r[1] ?? "").matchAll(/<c r="([A-Z]+)\d+"([^>]*?)(?:\/>|>(.*?)<\/c>)/gs)) {
        const value = /<v>([^<]*)<\/v>/.exec(c[3] ?? "")?.[1];
        const type = / t="([^"]+)"/.exec(c[2])?.[1];
        cells[c[1]] = type === "inlineStr" ? texts(c[3] ?? "") : type === "s" && value !== undefined ? shared[Number(value)] : decode(value ?? "");
      }
      return cells;
    });
    sheets.set(decode(/ name="([^"]+)"/.exec(m[0])![1]), rows);
  }
  return sheets;
}
