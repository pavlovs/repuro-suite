/* Demand model sums for the page, mirror of src/dm/model.py (project, run_rate, agg).
   Python computes every notice's value (lo/hi), basis, framework end and fit; this file only
   dates and sums, so cycle edits recalculate in the browser. tests/test_parity.py runs it under
   node against the Python totals. */
(function (root) {
  const DAY = 864e5;
  const dnum = s => Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)) / DAY;
  const year = n => new Date(n * DAY).getUTCFullYear();
  const iso = n => new Date(n * DAY).toISOString().slice(0, 10);
  const addY = (n, y) => n + Math.round(y * 365.25);
  const mid = (lo, hi) => (lo + hi) / 2;  // arithmetic, so mids add up across rows (as model.py)

  function init(P) {
    const F = P.facts;
    const M = {
      P, years: P.years, Y0: P.years[0], Y1: P.years[P.years.length - 1],
      cut: dnum(F.cut), winStart: dnum(F.win_start), winYears: F.win_years,
      classes: P.classes, tiers: P.tiers,
    };
    M.buyers = P.buyers.map((b, id) => ({
      id, name: b.n, city: b.c, land: b.l, type: b.t, lat: b.la, lon: b.lo,
      N: b.N.map(r => ({ nid: r[0], date: r[1], d: dnum(r[1]), kind: r[2], cls: r[3], fw: !!r[4], title: r[5], winner: r[6],
        lo: r[7], hi: r[8], basis: r[9], fwEnd: r[10] ? dnum(r[10]) : null, fwTerm: r[11], fit: r[12], lots: r[13],
        seg: r[14] === undefined ? -1 : r[14], med: r[15] === undefined ? true : !!r[15], W: r[16] || [],
        block: r[17] === undefined ? -1 : r[17] })),
      S: b.S.map(([i, t]) => ({ i, type: P.signal_types[t] })),
    }));
    return M;
  }

  /* Path A events in YEARS: framework re-tenders, replacements, recurring run-rate. */
  function events(M, b, cycles) {
    const out = [];
    b.N.forEach(n => {
      if (n.kind !== "A") return;
      if (n.fw) {
        if (n.fwEnd === null || n.fwEnd < M.cut) return;
        let t = n.fwEnd;
        while (year(t) <= M.Y1) {
          if (year(t) >= M.Y0) out.push({ n, year: year(t), at: t, lo: n.lo, hi: n.hi, type: "Framework re-tender" });
          t = addY(t, n.fwTerm);
        }
        return;
      }
      const L = cycles[M.classes[n.cls]];
      if (L) {
        const t = addY(n.d, L), y = year(t);
        if (y >= M.Y0 && y <= M.Y1) out.push({ n, year: y, at: t, lo: n.lo, hi: n.hi, type: "Replacement due" });
      } else if (n.d >= M.winStart) {
        M.years.forEach(y => out.push({ n, year: y, at: null, lo: n.lo / M.winYears, hi: n.hi / M.winYears, type: "Recurring run-rate" }));
      }
    });
    return out;
  }

  /* Path B: every award in the window, value / window length, each year. */
  function runRate(M, b) {
    const out = [];
    b.N.forEach(n => {
      if (n.kind !== "A" || n.d < M.winStart) return;
      M.years.forEach(y => out.push({ n, year: y, lo: n.lo / M.winYears, hi: n.hi / M.winYears }));
    });
    return out;
  }

  /* Dated signals for the dossier and the map: open tenders and announced purchases (TED), framework
     re-tenders and replacements from now to the end of the horizon (overdue replacements up to 12 months). */
  function signals(M, b, cycles) {
    const S = [];
    b.S.forEach(s => {
      const n = b.N[s.i];
      const at = s.type === "open tender" ? M.cut : Math.max(M.cut, addY(n.d, 1));
      S.push({ n, at, type: s.type === "open tender" ? "Open tender" : "Announced purchase", lo: n.lo, hi: n.hi });
    });
    b.N.forEach(n => {
      if (n.kind !== "A") return;
      if (n.fw) {
        if (n.fwEnd !== null && n.fwEnd >= M.cut && year(n.fwEnd) <= M.Y1) S.push({ n, at: n.fwEnd, type: "Framework re-tender", lo: n.lo, hi: n.hi });
        return;
      }
      const L = cycles[M.classes[n.cls]];
      if (!L) return;
      const t = addY(n.d, L);
      if (t >= M.cut - 365 && year(t) <= M.Y1) S.push({ n, at: t, type: "Replacement due", lo: n.lo, hi: n.hi, overdue: t < M.cut });
    });
    S.sort((a, b) => a.at - b.at);
    return S;
  }

  /* Sum items into {low, high, mid, obs}; mid is the arithmetic mean of the summed low and high. */
  function sum(items) {
    let lo = 0, hi = 0, olo = 0;
    items.forEach(e => { lo += e.lo; hi += e.hi; if (e.n.basis === 0) olo += e.lo; });
    return { low: lo, high: hi, mid: mid(lo, hi), obs: lo ? olo / lo : 0 };
  }

  /* Who wins: awards since the window start that pass ok(n), per winner index. A notice's value is
     split evenly across its named winners (mirror of model.winner_table). */
  function winners(M, buyers, ok) {
    const acc = new Map();
    buyers.forEach(b => b.N.forEach(n => {
      if (n.kind !== "A" || n.d < M.winStart || !n.W.length || !ok(n)) return;
      const k = n.W.length;
      n.W.forEach(wi => {
        let a = acc.get(wi);
        if (!a) { a = { wi, n: 0, lo: 0, hi: 0, olo: 0, buyers: new Set(), lands: new Set(), segs: {}, items: [] }; acc.set(wi, a); }
        a.n++; a.lo += n.lo / k; a.hi += n.hi / k; if (n.basis === 0) a.olo += n.lo / k;
        a.buyers.add(b.id); if (b.land && b.land !== "Unknown") a.lands.add(b.land);
        a.segs[n.seg] = (a.segs[n.seg] || 0) + 1; a.items.push({ b, n, share: 1 / k });
      });
    }));
    return [...acc.values()].map(a => Object.assign(a, { mid: mid(a.lo, a.hi) }));
  }

  const api = { init, events, runRate, signals, winners, sum, mid, dnum, iso, year };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.DM = api;
})(typeof window !== "undefined" ? window : this);
