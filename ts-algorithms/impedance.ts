// Impedance Calculator: trace impedance and stackup analysis.
interface Stackup {
  layers: number;
  dielectric: string;
  thickness_mm: number;
  copper_oz: number;
}
function impedance(stackup: Stackup, trace_mm: number, dielectric_const: number): number {
  const er = dielectric_const || 4.2;
  const h = stackup.thickness_mm;
  const w = trace_mm;
  const t = stackup.copper_oz * 0.035;
  const z0 = 60 * Math.log10((h + t) / (w + t));
  return Math.round(z0 * 10) / 10;
}
const args = process.argv.slice(2);
if (args.length >= 4) {
  const stackup = { layers: parseInt(args[0]), dielectric: args[1], thickness_mm: parseFloat(args[2]), copper_oz: parseFloat(args[3]) };
  const trace = parseFloat(args[4]) || 0.2;
  const er = parseFloat(args[5]) || 4.2;
  console.log(JSON.stringify({ impedance_ohms: impedance(stackup, trace, er), stackup, trace_mm: trace, dielectric_const: er }, null, 2));
} else {
  console.log("Impedance Calculator (TypeScript)");
  console.log("Usage: hardwareengineer ts-algorithms impedance.ts 4 FR4 0.2 0.5 0.2 4.2");
}
