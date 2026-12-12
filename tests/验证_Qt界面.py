"""在桌面版 Qt 内核里做一次最小界面冒烟检查。"""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from MiaoMiaoStudio import MiaoMiaoStudio


检查脚本 = r"""
(function () {
    var provider = document.getElementById("provider-select");
    provider.value = "volcengine";
    provider.dispatchEvent(new Event("change"));
    var model = document.getElementById("model-select");
    var originalLanguage = document.documentElement.lang;
    if (originalLanguage === "zh-CN") document.getElementById("language-button").click();
    var englishHero = document.getElementById("hero-title").textContent;
    if (originalLanguage === "zh-CN") document.getElementById("language-button").click();
    return JSON.stringify({
        providers: Array.from(provider.options).map(function (item) { return item.value; }),
        selectedProvider: provider.value,
        models: Array.from(model.options).map(function (item) { return {id:item.value, disabled:item.disabled}; }),
        selectedModel: model.value,
        chips: document.querySelectorAll("#action-chips .action-chip").length,
        mascotLoaded: document.querySelector(".welcome-mascots").complete,
        hero: document.getElementById("hero-title").textContent,
        englishHero: englishHero,
        endpoint: document.getElementById("endpoint-value").textContent,
        viewport: {width: window.innerWidth, height: window.innerHeight},
        documentHeight: document.documentElement.scrollHeight,
        needsVerticalScroll: document.documentElement.scrollHeight > window.innerHeight
    });
})()
"""


def main() -> int:
    app = QApplication(sys.argv)
    window = MiaoMiaoStudio()
    window.show()
    screenshot_path = sys.argv[1] if len(sys.argv) > 1 else ""

    def 检查页面() -> None:
        def 输出结果(result: str) -> None:
            if screenshot_path:
                window.grab().save(screenshot_path)
            print(result, flush=True)
            app.quit()

        window.web_view.page().runJavaScript(检查脚本, 输出结果)

    QTimer.singleShot(6500, 检查页面)
    QTimer.singleShot(20000, app.quit)
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
