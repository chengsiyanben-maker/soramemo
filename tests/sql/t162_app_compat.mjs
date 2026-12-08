// 12/8 審査中の改良の3：ストアに出した iPhone のアプリの版を、サーバーの変更で壊さないための見張り
//   アプリは web を中に入れて配るので、出した版は次の提出まで古い画面のまま。サーバー（移行・Edge Functions）だけ先に変わる。
//   tests/compat/app-*.json（tools/app_contract.mjs で作った、その版が呼ぶ一覧）を、全部の移行を流した最後の形で確かめる。
//   1. 関数（rpc）が public にある
//   2. アプリが渡す引数の名前を、どれか1つの形（重ね定義）が全部受け取れる
//   3. その形で、アプリが渡さない引数には初期値がある（新しく「必ず渡す」引数を足すと 1.0 から呼べなくなる）
//   4. anon か authenticated が実行できる
//   5. 表・ビュー（.from・/rest/v1/x）が public にある
//   6. サーバーの関数（Edge Functions）のフォルダがある
//   落ちたら：古い形の関数を残す（新しい名前で足す・引数に初期値を付ける）。どうしても変えるときは、直した版がストアに出て、
//   ほぼ全員が更新し終えてから、その版の json を消す。
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
const compatDir = new URL('../compat/', import.meta.url).pathname;
const fnDir = new URL('../../supabase/functions/', import.meta.url).pathname;
const db = new PGlite();
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
for (const f of fs.readdirSync(dir).filter((f) => f.endsWith('.sql')).sort()) await db.exec(fs.readFileSync(dir + f, 'utf8'));
let bad = 0, n = 0; const check = (label, ok, v) => { n++; if (!ok) { console.log('NG ' + label, v === undefined ? '' : JSON.stringify(v)); bad++; } };
const q = async (sql, p) => (await db.query(sql, p)).rows;

const files = fs.readdirSync(compatDir).filter((f) => /^app-.+\.json$/.test(f)).sort();
check('一覧のファイルがある', files.length > 0, files);
for (const f of files) {
  const c = JSON.parse(fs.readFileSync(compatDir + f, 'utf8'));
  const ver = f.replace(/^app-|\.json$/g, '');
  for (const [name, args] of Object.entries(c.rpc)) {
    const forms = await q(`select p.oid, p.pronargs, p.pronargdefaults, coalesce(p.proargnames, '{}') names, coalesce(p.proargmodes, '{}') modes,
        has_function_privilege('anon', p.oid, 'execute') anon, has_function_privilege('authenticated', p.oid, 'execute') auth
      from pg_proc p join pg_namespace n on n.oid = p.pronamespace where n.nspname = 'public' and p.proname = $1`, [name]);
    if (!forms.length) { check(`${ver} 関数 ${name} がある`, false); continue; }
    const fit = forms.filter((p) => {
      // 入る引数だけ（out・table の列は除く）
      const ins = p.names.filter((_, i) => !p.modes.length || ['i', 'b', 'v'].includes(p.modes[i]));
      const required = ins.slice(0, p.pronargs - p.pronargdefaults);
      if (args === null) return true;   // 引数が分からない呼び方：名前があればよい
      return args.every((a) => ins.includes(a)) && required.every((a) => args.includes(a));
    });
    check(`${ver} 関数 ${name}(${args === null ? '…' : args.join(', ')}) を呼べる形がある`, fit.length > 0, forms.map((p) => p.names));
    check(`${ver} 関数 ${name} を anon か authenticated が実行できる`, fit.some((p) => p.anon || p.auth));
  }
  for (const t of c.tables) {
    const r = await q(`select to_regclass('public.' || $1) is not null ok`, [t]);
    check(`${ver} 表 ${t} がある`, r[0].ok);
  }
  for (const fn of c.functions) check(`${ver} Edge Function ${fn} がある`, fs.existsSync(fnDir + fn + '/index.ts'));
  console.log(`${ver}: 関数 ${Object.keys(c.rpc).length}・表 ${c.tables.length}・Edge Functions ${c.functions.length}`);
}
console.log(bad ? `NG ${bad}/${n}` : `OK ${n} 項目`);
if (bad) process.exit(1);
