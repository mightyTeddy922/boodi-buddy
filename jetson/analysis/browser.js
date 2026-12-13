// Paste once into the dashboard developer console. Collect only durations and outcomes.
(() => {
  const node = document.getElementById("chat-status");
  if (!node) throw Error("대시보드를 먼저 여세요.");
  window.boodiTiming?.stop();
  const records = [];
  const states = new Map([["완료", "success"], ["실패", "failed"], ["실행 결과 미확인", "unknown"]]);
  let started = null;
  const observer = new MutationObserver(() => {
    const status = node.textContent.trim();
    if (status === "요청을 보내는 중입니다." && started === null) started = performance.now();
    if (!status || started === null || status.endsWith("중입니다.") || status.includes("확인하고 있어요")) return;
    const row = {origin: "browser", event: "chat", status: states.get(status) || "unresolved",
                 browser_ms: performance.now() - started};
    started = null;
    records.push(row);
    console.log("BOODI_TIMING " + JSON.stringify(row));
  });
  observer.observe(node, {childList: true, subtree: true, characterData: true});
  window.boodiTiming = {
    stop: () => observer.disconnect(),
    save: () => {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([records.map(r => JSON.stringify(r)).join("\n")], {type: "text/plain"}));
      a.download = "browser.jsonl";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    }
  };
})();
