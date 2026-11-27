// node tests/parity.js <payload.json>  ->  {"A": {year: [low, high]}, "B": {...}, "pools": {A: {A: .., B: ..}, B: ..},
//                                           "winners": {A: {key: [n, low, high]}, B: ..}}
// with default cycles. A and B: the medical-equipment view (med notices); pools: default segments;
// winners: hospital and purchasing-group buyers, default segments (as db meta "winners").
const fs = require("fs");
const path = require("path");
const DM = require(path.join(__dirname, "..", "static", "model.js"));
const P = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const M = DM.init(P);
const blank = () => { const o = {}; M.years.forEach(y => { o[y] = [0, 0]; }); return o; };
const out = { A: blank(), B: blank(), pools: { A: { A: blank(), B: blank() }, B: { A: blank(), B: blank() } }, winners: {} };
const on = {};
P.segments.forEach((s, i) => { if (s.on) on[i] = s.pool; });
const add = (o, e) => { o[e.year][0] += e.lo; o[e.year][1] += e.hi; };
M.buyers.forEach(b => {
  DM.events(M, b, P.cycles).forEach(e => { if (e.n.med) add(out.A, e); if (on[e.n.seg]) add(out.pools[on[e.n.seg]].A, e); });
  DM.runRate(M, b).forEach(e => { if (e.n.med) add(out.B, e); if (on[e.n.seg]) add(out.pools[on[e.n.seg]].B, e); });
});
const hosp = new Set(P.hospital_types);
["A", "B"].forEach(pool => {
  const W = DM.winners(M, M.buyers.filter(b => hosp.has(b.type)), n => on[n.seg] === pool);
  out.winners[pool] = {};
  W.forEach(a => { out.winners[pool][P.winners[a.wi].k] = [a.n, a.lo, a.hi]; });
});
process.stdout.write(JSON.stringify(out));
