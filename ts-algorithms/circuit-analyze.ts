// Circuit Analyzer: comprehensive circuit analysis.
interface Module { kind: string; value: string; package: string; pins: Record<string,string>; }
interface Connection { net: string; points: string[]; }
interface Circuit { modules: Record<string,Module>; netlist: {connections:Connection[]}; name:string; }
function analyze(circuit: Circuit) {
  let icCount = 0, capCount = 0, resCount = 0, dioCount = 0, indCount = 0, connCount = 0;
  const nets = new Set<string>();
  for (const conn of circuit.netlist.connections) nets.add(conn.net);
  for (const mod of Object.values(circuit.modules)) {
    if (["IC","MCU","LDO","BUCK","OPAMP","TIMER","COMP","RS485","CAN"].includes(mod.kind)) icCount++;
    if (mod.kind === "CAP") capCount++;
    if (mod.kind === "RES") resCount++;
    if (mod.kind === "DIODE" || mod.kind === "LED") dioCount++;
    if (mod.kind === "IND") indCount++;
    if (mod.kind === "CONN" || mod.kind === "USB_C" || mod.kind === "DC_JACK") connCount++;
  }
  return {
    name: circuit.name,
    totalComponents: Object.keys(circuit.modules).length,
    totalNets: nets.size,
    breakdown: { ic: icCount, capacitor: capCount, resistor: resCount, diode: dioCount, inductor: indCount, connector: connCount },
    complexity: Object.keys(circuit.modules).length > 20 ? "HIGH" : Object.keys(circuit.modules).length > 10 ? "MEDIUM" : "LOW",
  };
}
let input = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", c => input += c);
process.stdin.on("end", () => {
  const circuit: Circuit = JSON.parse(input);
  console.log(JSON.stringify(analyze(circuit), null, 2));
});
