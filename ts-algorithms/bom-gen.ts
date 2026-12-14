// BOM Generator: generates Bill of Materials from circuit.
// Usage: hardwareengineer ts-algorithms bom-gen.ts --name <circuit-name>

interface Module {
  kind: string;
  value: string;
  package: string;
  lcsc: string;
  pins: Record<string, string>;
}

interface BOMLine {
  ref: string;
  kind: string;
  value: string;
  package: string;
  lcsc: string;
  quantity: number;
}

function generateBOM(modules: Record<string, Module>): BOMLine[] {
  const lines: BOMLine[] = [];
  for (const [ref, mod] of Object.entries(modules)) {
    lines.push({
      ref,
      kind: mod.kind,
      value: mod.value,
      package: mod.package,
      lcsc: mod.lcsc,
      quantity: 1,
    });
  }
  return lines;
}

const args = process.argv.slice(2);
if (args.length > 0 && args[0] === "--json") {
  let input = "";
  process.stdin.setEncoding("utf8");
  process.stdin.on("data", (chunk) => input += chunk);
  process.stdin.on("end", () => {
    const circuit = JSON.parse(input);
    const bom = generateBOM(circuit.modules);
    const summary = {
      totalLines: bom.length,
      totalComponents: bom.reduce((s, l) => s + l.quantity, 0),
      byKind: {} as Record<string, number>,
      byPackage: {} as Record<string, number>,
      bom,
    };
    for (const line of bom) {
      summary.byKind[line.kind] = (summary.byKind[line.kind] || 0) + 1;
      summary.byPackage[line.package] = (summary.byPackage[line.package] || 0) + 1;
    }
    console.log(JSON.stringify(summary, null, 2));
  });
} else {
  console.log("BOM Generator (TypeScript)");
  console.log("Usage: echo '<circuit-json>' | hardwareengineer ts-algorithms bom-gen.ts --json");
}
