// そらメモ＋の App Store の購入の記録の確かめ方（apple_iap.ts）。作り物のルート・中間・葉で JWS を作って試す
import { assert, assertEquals, assertRejects } from "jsr:@std/assert@1";
import * as x509 from "npm:@peculiar/x509@1.14.0";
import { appleRow, BUNDLE_ID, JwsError, keepsStripe, verifyAppleJws } from "../functions/_shared/apple_iap.ts";

const alg = { name: "ECDSA", namedCurve: "P-256", hash: "SHA-256" };
const b64u = (b: Uint8Array) => btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const b64 = (b: ArrayBuffer) => btoa(String.fromCharCode(...new Uint8Array(b)));
const hex = (b: ArrayBuffer) => [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
const nb = new Date(Date.now() - 86400000), na = new Date(Date.now() + 86400000 * 365);

async function chain(opt: { leafOid?: boolean } = {}) {
  const rk = await crypto.subtle.generateKey(alg, true, ["sign", "verify"]) as CryptoKeyPair;
  const ik = await crypto.subtle.generateKey(alg, true, ["sign", "verify"]) as CryptoKeyPair;
  const lk = await crypto.subtle.generateKey(alg, true, ["sign", "verify"]) as CryptoKeyPair;
  const root = await x509.X509CertificateGenerator.createSelfSigned({ serialNumber: "01", name: "CN=Test Root", notBefore: nb, notAfter: na, keys: rk, signingAlgorithm: alg, extensions: [new x509.BasicConstraintsExtension(true, undefined, true)] });
  const inter = await x509.X509CertificateGenerator.create({ serialNumber: "02", subject: "CN=Test Inter", issuer: root.subject, notBefore: nb, notAfter: na, publicKey: ik.publicKey, signingKey: rk.privateKey, signingAlgorithm: alg, extensions: [new x509.BasicConstraintsExtension(true, 0, true), new x509.Extension("1.2.840.113635.100.6.2.1", false, new Uint8Array([5, 0]))] });
  const leaf = await x509.X509CertificateGenerator.create({ serialNumber: "03", subject: "CN=Test Leaf", issuer: inter.subject, notBefore: nb, notAfter: na, publicKey: lk.publicKey, signingKey: ik.privateKey, signingAlgorithm: alg, extensions: opt.leafOid === false ? [] : [new x509.Extension("1.2.840.113635.100.6.11.1", false, new Uint8Array([5, 0]))] });
  const rootSha256 = hex(await crypto.subtle.digest("SHA-256", root.rawData));
  const sign = async (payload: unknown) => {
    const h = b64u(new TextEncoder().encode(JSON.stringify({ alg: "ES256", x5c: [leaf, inter, root].map((c) => b64(c.rawData)) })));
    const p = b64u(new TextEncoder().encode(JSON.stringify(payload)));
    const s = new Uint8Array(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, lk.privateKey, new TextEncoder().encode(h + "." + p)));
    return `${h}.${p}.${b64u(s)}`;
  };
  return { rootSha256, sign };
}

const UID = "0b7a1c7e-1111-4222-8333-944455556666";
const tx = (o: Record<string, unknown> = {}) => ({ bundleId: BUNDLE_ID, productId: "jp.soramemo.app.plus.month", originalTransactionId: "2000000123", transactionId: "2000000999", expiresDate: Date.now() + 86400000 * 30, appAccountToken: UID, environment: "Sandbox", ...o });

Deno.test("Apple の鎖で署名された JWS は中身を返す", async () => {
  const c = await chain();
  const p = await verifyAppleJws(await c.sign(tx()), { rootSha256: c.rootSha256 });
  assertEquals(p.productId, "jp.soramemo.app.plus.month");
});

Deno.test("ルートが Apple でなければ断る（本物の指紋のまま）", async () => {
  const c = await chain();
  await assertRejects(() => verifyAppleJws("a.b", {}), JwsError);
  await assertRejects(async () => verifyAppleJws(await c.sign(tx())), JwsError, "ルート");
});

Deno.test("中身を書き換えたら断る", async () => {
  const c = await chain();
  const [h, , s] = (await c.sign(tx())).split(".");
  const fake = b64u(new TextEncoder().encode(JSON.stringify(tx({ expiresDate: Date.now() + 1e12 }))));
  await assertRejects(() => verifyAppleJws(`${h}.${fake}.${s}`, { rootSha256: c.rootSha256 }), JwsError, "署名");
});

Deno.test("葉に Apple の印がなければ断る", async () => {
  const c = await chain({ leafOid: false });
  await assertRejects(async () => verifyAppleJws(await c.sign(tx()), { rootSha256: c.rootSha256 }), JwsError, "印");
});

Deno.test("購入の記録を表の1行にする", () => {
  const now = Date.now();
  const r = appleRow(tx(), UID, { now });
  assert("row" in r);
  assertEquals(r.row.status, "active");
  assertEquals(r.row.provider, "apple");
  assertEquals(r.row.provider_subscription, "2000000123");
  assertEquals((appleRow(tx({ expiresDate: now - 1000 }), UID, { now }) as { row: { status: string } }).row.status, "canceled");
  assertEquals((appleRow(tx({ revocationDate: now - 10 }), UID, { now }) as { row: { status: string } }).row.status, "canceled");
  assertEquals((appleRow(tx({ expiresDate: now - 1000 }), UID, { now, graceUntil: now + 3600000 }) as { row: { status: string } }).row.status, "active");
});

Deno.test("ほかのアプリ・商品・人の記録は使わない", () => {
  assertEquals(appleRow(tx({ bundleId: "com.example" }), UID), { reason: "bundle" });
  assertEquals(appleRow(tx({ productId: "jp.soramemo.app.coins" }), UID), { reason: "product" });
  assertEquals(appleRow(tx({ appAccountToken: "99999999-1111-4222-8333-944455556666" }), UID), { reason: "account" });
});

Deno.test("ウェブで加入中の人の行は上書きしない", () => {
  const now = Date.now();
  assert(keepsStripe({ provider: "stripe", status: "active", current_period_end: new Date(now + 1e6).toISOString() }, now));
  assert(!keepsStripe({ provider: "stripe", status: "canceled", current_period_end: null }, now));
  assert(!keepsStripe({ provider: "apple", status: "active", current_period_end: null }, now));
  assert(!keepsStripe(null, now));
});
