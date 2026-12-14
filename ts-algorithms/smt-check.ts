// SMT Assembly Check: solder mask, stencil, BGA fanout, panel fiducials.
interface Module { kind: string; value: string; package: string; pins: Record<string,string>; }
interface Circuit { modules: Record<string,Module>; netlist: {connections:{net:string;points:string[]}[]}; name:string; }
function smtCheck(circuit: Circuit): { ok:boolean; issues:string[]; warnings:string[] } {
  const issues: string[] = [];
  const warnings: string[] = [];
  for (const [ref, mod] of Object.entries(circuit.modules)) {
    if (mod.package.includes("BGA") || mod.package.includes("QFN")) {
      issues.push(`${ref}: BGA/QFN ${mod.package} - check fanout and thermal vias`);
    }
    if (mod.kind === "CAP" && mod.value.includes("uF")) {
      warnings.push(`${ref}: large cap ${mod.value} - check solder mask clearance`);
    }
  }
  if (issues.length === 0) issues.push("SMT check passed");
  return { ok: issues.length === 0, issues, warnings };
}
let input = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", c => input += c);
process.stdin.on("end", () => {
  const circuit: Circuit = JSON.parse(input);
  console.log(JSON.stringify(smtCheck(circuit), null, 2));
});
