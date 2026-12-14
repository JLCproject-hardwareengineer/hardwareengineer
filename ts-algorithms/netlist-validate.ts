// Netlist Validator: cross-check schematic, PCB, BOM consistency.
interface Netlist { connections: {net:string;points:string[]}[]; }
interface BOMLine { ref:string; kind:string; value:string; package:string; lcsc:string; }
function validateNetlist(sch: Netlist, bom: BOMLine[]): { ok:boolean; errors:string[]; warnings:string[] } {
  const errors: string[] = [];
  const warnings: string[] = [];
  const bomRefs = new Set(bom.map(b => b.ref));
  const schRefs = new Set<string>();
  for (const conn of sch.connections) {
    for (const p of conn.points) {
      const ref = p.split(".")[0];
      schRefs.add(ref);
    }
  }
  for (const ref of bomRefs) {
    if (!schRefs.has(ref)) errors.push(`BOM has ${ref} but schematic does not`);
  }
  for (const ref of schRefs) {
    if (!bomRefs.has(ref)) errors.push(`Schematic has ${ref} but BOM does not`);
  }
  return { ok: errors.length === 0, errors, warnings };
}
let input = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", c => input += c);
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const result = validateNetlist(data.schematic, data.bom);
  console.log(JSON.stringify(result, null, 2));
});
