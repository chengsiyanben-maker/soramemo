// iPhone のアプリの中身（src/index.html を組み立てたもの）が、サーバーの何を呼んでいるかを書き出す（12/8 審査中の改良の3）
//   アプリは web を中に入れて配るので、ストアの版は次に出し直すまで古い画面のまま。サーバーだけ先に変わる。
//   そのため、出した版が呼ぶ関数・引数・表・サーバーの関数（Edge Functions）の一覧を tests/compat/app-<版>.json に固定し、
//   tests/sql/t162_app_compat.mjs で「全部の移行を流した最後の形」がその一覧を満たすかを確かめる。
//
//   使い方：node tools/app_contract.mjs src/index.html > tests/compat/app-1.0.json
//           （新しい版をストアに出したら、その版のファイルを足す。古い版は、ほぼ全員が更新し終えるまで消さない）
import fs from "node:fs";

const file = process.argv[2] || new URL("../src/index.html", import.meta.url).pathname;
const html = fs.readFileSync(file, "utf8");

// 呼び出しの名前のあとの最初の {…} から、1段目のキーを拾う（"name", { p_a:…, p_b } の p_a・p_b）
function argKeys(from){
  let i = from;
  while(i < html.length && /[\s,]/.test(html[i])) i++;
  if(html[i] !== "{") return null;   // 変数を渡しているなどで分からない → 名前だけ確かめる
  const keys = new Set(); let depth = 0, expectKey = true;
  for(; i < html.length; i++){
    const c = html[i];
    if(c === '"' || c === "'" || c === "`"){ i++; while(i < html.length && html[i] !== c){ if(html[i] === "\\") i++; i++; } expectKey = false; continue; }
    if("{[(".includes(c)){ depth++; if(depth === 1) expectKey = true; continue; }
    if("}])".includes(c)){ depth--; if(depth === 0) break; continue; }
    if(depth !== 1) continue;
    if(c === ","){ expectKey = true; continue; }
    if(c === ":"){ expectKey = false; continue; }
    if(expectKey && /[A-Za-z_$]/.test(c)){
      const m = /^[A-Za-z_$][\w$]*/.exec(html.slice(i)); const k = m[0]; i += k.length;
      let j = i; while(/\s/.test(html[j])) j++;
      if(html[j] === ":" || html[j] === "," || html[j] === "}"){ if(!k.startsWith("...")) keys.add(k); }
      expectKey = false; i--; continue;
    }
    if(c === "." && html.slice(i, i + 3) === "..."){ return null; }   // 広げて渡す → 引数は分からない
  }
  return [...keys].sort();
}

const rpc = new Map();
const addRpc = (name, keys) => {
  const cur = rpc.get(name);
  if(cur === undefined) rpc.set(name, keys);
  else if(cur && keys) rpc.set(name, [...new Set([...cur, ...keys])].sort());
  // 1か所でも分からない呼び方があれば、分かった分だけ確かめる（null にはしない）
  else if(!cur && keys) rpc.set(name, keys);
};
// sb.rpc("x", {…})・postRpc("x", {…})・coRpc("x", {…})
for(const m of html.matchAll(/\b(?:\.rpc|postRpc|coRpc)\(\s*"([a-z0-9_]+)"\s*/g)) addRpc(m[1], argKeys(m.index + m[0].length));
// fetch(… "/rest/v1/rpc/x" …)：引数は JSON.stringify の中なので名前だけ
for(const m of html.matchAll(/rest\/v1\/rpc\/([a-z0-9_]+)/g)) addRpc(m[1], null);

const tables = new Set();
for(const m of html.matchAll(/\.from\(\s*"([a-z0-9_]+)"/g)) tables.add(m[1]);
for(const m of html.matchAll(/rest\/v1\/([a-z0-9_]+)\?/g)) if(m[1] !== "rpc") tables.add(m[1]);

const fns = new Set();
for(const m of html.matchAll(/functions\/v1\/([a-z0-9_-]+)/g)) fns.add(m[1]);
for(const m of html.matchAll(/\.invoke\(\s*"([a-z0-9_-]+)"/g)) fns.add(m[1]);

const out = {
  note: "iPhone のアプリの版が呼ぶサーバーの一覧。tools/app_contract.mjs で作る。手で直さない",
  rpc: Object.fromEntries([...rpc].sort(([a], [b]) => a.localeCompare(b))),
  tables: [...tables].sort(),
  functions: [...fns].sort(),
};
process.stdout.write(JSON.stringify(out, null, 1) + "\n");
