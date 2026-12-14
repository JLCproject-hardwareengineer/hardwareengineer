// Power Budget Analyzer: calculates total power consumption.
interface Module { kind: string; value: string; pins: Record<string,string>; }
interface Circuit { modules: Record<string,Module>; netlist: {connections:{net:string;points:string[]}[]}; name:string; }

function powerBudget(circuit: Circuit) {
  let totalCurrent = 0;
  const rails: Record<string,number> = {};
  for (const conn of circuit.netlist.connections) {
    if (conn.net === "5V" || conn.net === "3V3" || conn.net === "VCC") {
      for (const p of conn.points) {
        const mod = Object.values(circuit.modules).find(m => p.startsWith(m.kind[0] + "1") || p.includes("."));
        if (mod && mod.kind === "IC") totalCurrent += 0.05;
      }
    }
  }
  return {
    totalCurrent_mA: Math.round(totalCurrent * 1000),
    voltage: 5,
    totalPower_mW: Math.round(totalCurrent * 5 * 1000),
    rails,
  };
}

let input = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", c => input += c);
process.stdin.on("end", () => {
  const circuit: Circuit = JSON.parse(input);
  console.log(JSON.stringify(powerBudget(circuit), null, 2));
});
