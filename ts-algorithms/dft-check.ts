// DFT Analysis: Design for Testability check.
interface Module { kind: string; value: string; pins: Record<string,string>; }
interface Circuit { modules: Record<string,Module>; netlist: {connections:{net:string;points:string[]}[]}; name:string; }
function dftCheck(circuit: Circuit): { ok:boolean; score:number; issues:string[] } {
  const issues: string[] = [];
  let score = 100;
  for (const [ref, mod] of Object.entries(circuit.modules)) {
    if (mod.kind === "IC" || mod.kind === "MCU") {
      const hasTestPoint = circuit.netlist.connections.some(c => c.net.includes("TEST") || c.net.includes("TP"));
      if (!hasTestPoint) { issues.push(`${ref}: no test points near IC`); score -= 10; }
    }
  }
  if (issues.length === 0) issues.push("DFT check passed");
  return { ok: score >= 80, score, issues };
}
let input = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", c => input += c);
process.stdin.on("end", () => {
  const circuit: Circuit = JSON.parse(input);
  console.log(JSON.stringify(dftCheck(circuit), null, 2));
});
