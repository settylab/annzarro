// Writes, as JSON on stdout, every `annzarro agent connect` command the Connect text prints for every case of the table (read by
// annzarro/tests/agent/bridge/test_prompt_vs_bridge.py, which asks the bridge whether it would send the code).
import { composePrompt } from "../../../static/js/agents/connect-prompt.js";

const INSTANCE = "3f9c21ab6d0e4c57a1b2c3d4e5f60718";
const base = { desktop: false, loopbackBrowser: false, plainHttpBeyondLoopback: false, browserAddress: "https://lab.example.org/annzarro", browserHostname: "lab.example.org",
    browserPort: "", serverPort: 8765, prefix: "/annzarro", instance: INSTANCE, certSha256: null, machine: "node01", inJob: false, publicUrl: null, reachNote: null, localConnect: true };
const local = { ...base, loopbackBrowser: true, browserAddress: "http://localhost:8765", browserHostname: "localhost", browserPort: "8765", prefix: "" };
const cases = [
    ["loopback_here", local, { where: "here" }], ["loopback_server_other_user", local, { where: "server_other_user" }], ["loopback_elsewhere", local, { where: "elsewhere" }],
    ["loopback_here_tunnel", { ...local, browserAddress: "http://localhost:9000", browserPort: "9000" }, { where: "here" }],
    ["loopback_server_https", { ...local, https: true, certSha256: "a".repeat(64) }, { where: "server_other_user" }],
    ["network_reach", base, { reach: "yes" }], ["network_proxy", base, { reach: "proxy", proxy: "socks5h://127.0.0.1:1080" }], ["network_unsure", base, { reach: "unsure" }],
    ["desktop", { ...local, desktop: true }, {}],
    ["public_url", { ...base, publicUrl: "https://agents.example.org/annzarro" }, { reach: "yes" }],
    ["network_pinned", { ...base, certSha256: "b".repeat(64) }, { reach: "yes" }],
    ["login_plain_http", { ...local, login: true, localConnect: false }, { where: "here" }],
    ["login_plain_http_network", { ...base, login: true, localConnect: false, plainHttpBeyondLoopback: true, browserAddress: "http://lab.example.org/annzarro" }, { reach: "yes" }],
    ["no_run_file_here", { ...local, localConnect: false }, { where: "here" }],
    ["no_run_file_other_user", { ...local, localConnect: false }, { where: "server_other_user" }],
    ["no_run_file_elsewhere", { ...local, localConnect: false }, { where: "elsewhere" }],
];
// the converse direction (3k item 2): every loopback answer under each scheme of the server and of the browser, with the address its text would name
for (const where of ["here", "server_other_user", "elsewhere"]) {
    for (const https of [true, false]) {
        const f = { ...local, localConnect: false, https, certSha256: https ? "c".repeat(64) : null, browserAddress: `${https ? "https" : "http"}://localhost:8765` };
        cases.push([`scheme_${where}_${https ? "tls" : "plain"}`, f, { where }]);
    }
}
const named = (facts, answers) => {
    if (facts.loopbackBrowser && !facts.desktop && ["server_other_user", "elsewhere"].includes(answers.where)) return `${facts.https ? "https" : "http"}://127.0.0.1:${facts.serverPort}${facts.prefix}`;
    return (!facts.loopbackBrowser && facts.publicUrl) || facts.browserAddress;
};
const out = [];
for (const [name, facts, answers] of cases) {
    const r = composePrompt({ facts, answers, dataset: "a.zarr", code: "K7QF-2MXD-9HRT-W4PC", docsUrl: "https://annzarro.readthedocs.io/en/latest/agents.html" });
    const commands = (r.text || "").split("\n").filter((l) => /annzarro agent connect/.test(l)).map((l) => l.slice(l.indexOf("annzarro agent connect")).split("`")[0].trim());
    out.push({ case: name, kind: r.kind, needsCode: r.needsCode, localConnect: facts.localConnect, address: named(facts, answers), commands, lines: (r.text || "").split("\n"), text: r.text, code: "K7QF-2MXD-9HRT-W4PC" });
}
process.stdout.write(JSON.stringify(out));
