// EMC Pre-Check: checks for common EMC issues in circuit design.
interface Module { kind: string; value: string; pins: Record<string,string>; }
interface Circuit { modules: Record<string,Module>; netlist: {connections:{net:string;points:string[]}[]}; name:string; }
function emcCheck(circuit: Circuit): { ok:boolean; issues:string[]; severity:string } {
  const issues: string[] = [];
  let sev = "LOW";
  for (const [ref, mod] of Object.entries(circuit.modules)) {
    if (mod.kind === "BUCK" || mod.kind === "BOOST") {
      issues.push(`Switching converter ${ref} (${mod.value}) - check input filter and layout`);
      sev = "MEDIUM";
    }
    if (mod.kind === "MOTOR" || mod.kind === "RELAY") {
      issues.push(`Inductive load ${ref} - ensure flyback diode and snubber`);
      sev = "MEDIUM";
    }
  }
  if (issues.length === 0) issues.push("No EMC issues detected");
  return { ok: sev === "LOW", issues, severity: sev };
}
let input = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", c => input += c);
process.stdin.on("end", () => {
  const circuit: Circuit = JSON.parse(input);
  console.log(JSON.stringify(emcCheck(circuit), null, 2));
});
