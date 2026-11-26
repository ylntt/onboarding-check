import React, { useState, useMemo } from "react";
import { renderToString } from "react-dom/server";
import { readFileSync } from "node:fs";
import { jsxs, jsx, Fragment } from "react/jsx-runtime";
const SEVERITY_ORDER = ["P0", "P1", "P2", "INFO"];
const SEVERITY_LABEL = {
  P0: "阻塞",
  P1: "重要",
  P2: "次要",
  INFO: "提示"
};
const CATEGORY_LABEL = {
  docs: "文档",
  deps: "依赖",
  run: "启动",
  windows: "跨平台",
  paths: "路径",
  secrets: "密钥"
};
function scoreColor(score) {
  if (score === null || score === void 0) return "#98a2b3";
  if (score >= 85) return "#067647";
  if (score >= 70) return "#4d7c0f";
  if (score >= 50) return "#dc6803";
  return "#d92d20";
}
function ScoreRing({ value }) {
  const radius = 82;
  const circumference = 2 * Math.PI * radius;
  const clamped = Math.max(0, Math.min(100, value ?? 0));
  const offset = circumference * (1 - clamped / 100);
  const color = scoreColor(value);
  return /* @__PURE__ */ jsxs("div", { className: "ring-wrap", children: [
    /* @__PURE__ */ jsxs("div", { className: "ring", children: [
      /* @__PURE__ */ jsxs("svg", { viewBox: "0 0 200 200", width: "190", height: "190", children: [
        /* @__PURE__ */ jsx("circle", { cx: "100", cy: "100", r: radius, fill: "none", stroke: "#eef1f5", strokeWidth: "13" }),
        /* @__PURE__ */ jsx(
          "circle",
          {
            cx: "100",
            cy: "100",
            r: radius,
            fill: "none",
            stroke: color,
            strokeWidth: "13",
            strokeLinecap: "round",
            strokeDasharray: circumference,
            strokeDashoffset: offset,
            transform: "rotate(-90 100 100)",
            style: { transition: "stroke-dashoffset .9s cubic-bezier(.4,0,.2,1)" }
          }
        )
      ] }),
      /* @__PURE__ */ jsx("div", { className: "ring__value", children: /* @__PURE__ */ jsxs("div", { children: [
        /* @__PURE__ */ jsx("div", { className: "ring__num", style: { color }, children: value === null || value === void 0 ? "—" : Math.round(value) }),
        /* @__PURE__ */ jsx("div", { className: "ring__unit", children: "/ 100" })
      ] }) })
    ] }),
    /* @__PURE__ */ jsx("div", { className: "ring__caption", children: "接入就绪度" })
  ] });
}
function Counts({ summary = {} }) {
  const items = [
    ["P0", "阻塞", summary.P0 || 0],
    ["P1", "重要", summary.P1 || 0],
    ["P2", "次要", summary.P2 || 0],
    ["INFO", "提示", summary.INFO || 0]
  ];
  return /* @__PURE__ */ jsx("div", { className: "counts", children: items.map(([key, label, value]) => /* @__PURE__ */ jsxs("div", { className: `count count--${key.toLowerCase()}`, children: [
    /* @__PURE__ */ jsx("b", { children: value }),
    /* @__PURE__ */ jsx("span", { children: label })
  ] }, key)) });
}
function DimensionBars({ dimensions }) {
  return /* @__PURE__ */ jsx("div", { className: "dims", children: dimensions.map((dim) => {
    const value = dim.score;
    const color = scoreColor(value);
    return /* @__PURE__ */ jsxs("div", { style: { display: "contents" }, children: [
      /* @__PURE__ */ jsxs("div", { className: "dim", children: [
        /* @__PURE__ */ jsx("span", { className: "dim__name", children: dim.label }),
        /* @__PURE__ */ jsx("span", { className: "dim__track", children: /* @__PURE__ */ jsx(
          "span",
          {
            className: "dim__fill",
            style: { width: `${value ?? 0}%`, background: color }
          }
        ) }),
        /* @__PURE__ */ jsx("span", { className: "dim__score", style: { color }, children: value === null ? "—" : value })
      ] }),
      /* @__PURE__ */ jsxs("div", { className: "dim__meta", children: [
        "通过 ",
        dim.passed,
        "/",
        dim.applicable,
        " 项 · 权重 ",
        dim.weight,
        value === null && " · 本维度不适用",
        dim.confidence < 0.6 && value !== null && " · 证据偏少"
      ] })
    ] }, dim.key);
  }) });
}
const HINTS = {
  READY: "文档、依赖、启动链路都齐，基本可以拉下来就跑。",
  MINOR_FIX: "有几处小坑，按清单处理半天内可开工。",
  NEEDS_WORK: "存在结构性缺口，建议先集中改造 1–3 天再接入。",
  NOT_READY: "问题比较密集，直接接入会反复返工。",
  BLOCKED: "检出疑似明文凭据，接入前必须先轮换密钥并清理提交历史。"
};
function Verdict({ score }) {
  const blocked = score.blocked;
  const accent = score.verdict_color || "#667085";
  return /* @__PURE__ */ jsxs("div", { className: `verdict ${blocked ? "verdict--blocked" : ""}`, children: [
    /* @__PURE__ */ jsx("span", { className: "verdict__bar", style: { background: accent } }),
    /* @__PURE__ */ jsxs("div", { style: { flex: 1 }, children: [
      /* @__PURE__ */ jsx("div", { className: "verdict__label", style: { color: blocked ? "#b42318" : void 0 }, children: score.verdict_label }),
      /* @__PURE__ */ jsx("div", { className: "verdict__hint", children: blocked ? HINTS.BLOCKED : HINTS[score.verdict] || "" })
    ] }),
    score.insufficient && /* @__PURE__ */ jsx("span", { className: "chip chip--off", children: "样本不足，结论偏保守" })
  ] });
}
const CATEGORY_TABS = [
  ["all", "全部"],
  ["secrets", "密钥"],
  ["docs", "文档"],
  ["deps", "依赖"],
  ["run", "启动"],
  ["windows", "跨平台"],
  ["paths", "路径"]
];
function Facts({ facts, summary }) {
  const [severity, setSeverity] = useState("all");
  const [category, setCategory] = useState("all");
  const [openId, setOpenId] = useState(null);
  const filtered = useMemo(() => {
    return facts.filter(
      (f) => (severity === "all" || f.severity === severity) && (category === "all" || f.category === category)
    );
  }, [facts, severity, category]);
  return /* @__PURE__ */ jsxs(Fragment, { children: [
    /* @__PURE__ */ jsxs("div", { className: "section-title", children: [
      "风险清单 ",
      /* @__PURE__ */ jsxs("span", { children: [
        "共 ",
        facts.length,
        " 条，按严重度排序"
      ] })
    ] }),
    /* @__PURE__ */ jsxs("div", { className: "filters", children: [
      /* @__PURE__ */ jsx(
        "button",
        {
          className: `filter ${severity === "all" ? "filter--active" : ""}`,
          onClick: () => setSeverity("all"),
          children: "全部"
        }
      ),
      SEVERITY_ORDER.map((key) => /* @__PURE__ */ jsxs(
        "button",
        {
          className: `filter ${severity === key ? "filter--active" : ""}`,
          onClick: () => setSeverity(key),
          children: [
            key,
            " ",
            SEVERITY_LABEL[key],
            " · ",
            summary[key] || 0
          ]
        },
        key
      ))
    ] }),
    /* @__PURE__ */ jsx("div", { className: "filters", children: CATEGORY_TABS.map(([key, label]) => /* @__PURE__ */ jsx(
      "button",
      {
        className: `filter ${category === key ? "filter--active" : ""}`,
        onClick: () => setCategory(key),
        children: label
      },
      key
    )) }),
    filtered.length === 0 ? /* @__PURE__ */ jsx("div", { className: "empty", children: "这一筛选下没有条目。" }) : /* @__PURE__ */ jsx("div", { className: "facts", children: filtered.map((fact) => {
      const open = openId === fact.id;
      return /* @__PURE__ */ jsxs(
        "article",
        {
          className: `fact ${open ? "fact--open" : ""}`,
          onClick: () => setOpenId(open ? null : fact.id),
          children: [
            /* @__PURE__ */ jsx("span", { className: `sev sev--${fact.severity}`, children: fact.severity }),
            /* @__PURE__ */ jsxs("div", { className: "fact__body", children: [
              /* @__PURE__ */ jsxs("div", { className: "fact__head", children: [
                /* @__PURE__ */ jsx("span", { className: "fact__title", children: fact.title }),
                /* @__PURE__ */ jsx("span", { className: "fact__rule", children: fact.rule_id }),
                fact.gate && /* @__PURE__ */ jsx("span", { className: "chip chip--off", children: "阻塞项" }),
                fact.file && /* @__PURE__ */ jsxs("span", { className: "fact__loc", children: [
                  fact.file,
                  fact.line ? `:${fact.line}` : ""
                ] })
              ] }),
              fact.snippet && /* @__PURE__ */ jsx("div", { className: "fact__snippet", children: fact.snippet }),
              open && /* @__PURE__ */ jsxs("dl", { className: "fact__detail", children: [
                /* @__PURE__ */ jsxs("div", { children: [
                  /* @__PURE__ */ jsx("dt", { children: "影响" }),
                  /* @__PURE__ */ jsx("dd", { children: fact.impact || "—" })
                ] }),
                /* @__PURE__ */ jsxs("div", { children: [
                  /* @__PURE__ */ jsx("dt", { children: "建议" }),
                  /* @__PURE__ */ jsx("dd", { children: fact.fix || "—" })
                ] }),
                /* @__PURE__ */ jsxs("div", { children: [
                  /* @__PURE__ */ jsx("dt", { children: "证据定位" }),
                  /* @__PURE__ */ jsxs("dd", { className: "mono", children: [
                    fact.id,
                    " · 置信度 ",
                    fact.confidence
                  ] })
                ] }),
                /* @__PURE__ */ jsxs("div", { children: [
                  /* @__PURE__ */ jsx("dt", { children: "分类" }),
                  /* @__PURE__ */ jsx("dd", { children: CATEGORY_LABEL[fact.category] || fact.category })
                ] })
              ] })
            ] })
          ]
        },
        fact.id
      );
    }) })
  ] });
}
const STATUS_LABEL = {
  ok: "AI 已参与",
  fallback: "AI 降级（规则模板）",
  disabled: "AI 未启用",
  invalid: "AI 输出未通过校验"
};
function AiCard({ ai, facts }) {
  var _a, _b, _c, _d;
  if (!ai) return null;
  const ok = ai.status === "ok";
  const byId = Object.fromEntries((facts || []).map((f) => [f.id, f]));
  const estimate = ai.onboarding_estimate || {};
  return /* @__PURE__ */ jsxs("section", { className: "card ai", children: [
    /* @__PURE__ */ jsxs("div", { className: "ai__head", children: [
      /* @__PURE__ */ jsx("div", { className: "card__title", style: { margin: 0 }, children: "AI 接入建议" }),
      /* @__PURE__ */ jsx("span", { className: ok ? "chip chip--ok" : "chip chip--off", children: ok ? `${STATUS_LABEL.ok} · ${ai.model || ""}` : STATUS_LABEL[ai.status] || ai.status })
    ] }),
    /* @__PURE__ */ jsx("p", { className: "ai__summary", children: ai.executive_summary }),
    /* @__PURE__ */ jsxs("div", { className: "ai__grid", children: [
      /* @__PURE__ */ jsxs("div", { className: "estimate", children: [
        /* @__PURE__ */ jsxs("div", { className: "estimate__num", children: [
          estimate.days_min ?? "—",
          /* @__PURE__ */ jsxs("small", { children: [
            " – ",
            estimate.days_max ?? "—",
            " 人天"
          ] })
        ] }),
        /* @__PURE__ */ jsx("div", { className: "estimate__why", children: estimate.reason || "预计接入工时" })
      ] }),
      /* @__PURE__ */ jsx("div", { className: "plan", children: (ai.fix_plan || []).map((day) => /* @__PURE__ */ jsxs("div", { className: "plan__day", children: [
        /* @__PURE__ */ jsxs("span", { className: "plan__badge", children: [
          "第 ",
          day.day,
          " 天"
        ] }),
        /* @__PURE__ */ jsx("ul", { className: "plan__tasks", children: day.tasks.map((task, index) => /* @__PURE__ */ jsx("li", { children: task }, index)) })
      ] }, day.day)) })
    ] }),
    ((_a = ai.top_risks_ranked) == null ? void 0 : _a.length) > 0 && /* @__PURE__ */ jsxs("div", { style: { marginTop: 18 }, children: [
      /* @__PURE__ */ jsx("div", { className: "card__title", children: "AI 认为最该先处理的" }),
      /* @__PURE__ */ jsx("div", { className: "facts", style: { gap: 6 }, children: ai.top_risks_ranked.map((item) => {
        const fact = byId[item.evidence_id];
        return /* @__PURE__ */ jsxs(
          "div",
          {
            style: { display: "flex", gap: 10, alignItems: "flex-start", fontSize: 13.5 },
            children: [
              /* @__PURE__ */ jsx("span", { className: `sev sev--${(fact == null ? void 0 : fact.severity) || "INFO"}`, children: (fact == null ? void 0 : fact.severity) || "—" }),
              /* @__PURE__ */ jsxs("span", { style: { color: "var(--ink-2)" }, children: [
                /* @__PURE__ */ jsx("b", { children: (fact == null ? void 0 : fact.title) || item.evidence_id }),
                "：",
                item.why_it_matters
              ] })
            ]
          },
          item.evidence_id
        );
      }) })
    ] }),
    ((_b = ai.blocked_claims) == null ? void 0 : _b.length) > 0 && /* @__PURE__ */ jsxs("div", { className: "ai__blocked", children: [
      "⚠️ 已拦截 ",
      ai.blocked_claims.length,
      " 条无证据支撑的 AI 结论（引用的证据在本次扫描结果中不存在）。"
    ] }),
    ((_c = ai.disagreements) == null ? void 0 : _c.length) > 0 && /* @__PURE__ */ jsxs("div", { className: "ai__note ai__warn", children: [
      /* @__PURE__ */ jsx("b", { children: "与规则结论存在分歧，以规则为准：" }),
      /* @__PURE__ */ jsx("ul", { style: { margin: "6px 0 0", paddingLeft: 18 }, children: ai.disagreements.map((item, index) => /* @__PURE__ */ jsx("li", { children: item }, index)) })
    ] }),
    /* @__PURE__ */ jsx("div", { className: "ai__note", children: ok ? `AI 只做解释与排期，不参与分数计算；本次耗时 ${ai.latency_ms || 0}ms，输入画像 ${ai.profile_chars || 0} 字符。` : `降级原因：${ai.reason || "未配置模型"}。报告主体不受影响。` }),
    ((_d = ai.caveats) == null ? void 0 : _d.length) > 0 && /* @__PURE__ */ jsxs("div", { className: "ai__note", children: [
      /* @__PURE__ */ jsx("b", { children: "AI 自述局限：" }),
      ai.caveats.join("；")
    ] })
  ] });
}
function Heatmap({ files }) {
  if (!files || files.length === 0) return null;
  const max = Math.max(...files.map((f) => f.score), 1);
  return /* @__PURE__ */ jsxs("section", { className: "card", style: { marginTop: 16 }, children: [
    /* @__PURE__ */ jsx("div", { className: "card__title", children: "问题最集中的文件" }),
    /* @__PURE__ */ jsx("div", { className: "heat", children: files.map((item) => /* @__PURE__ */ jsxs("div", { className: "heat__row", children: [
      /* @__PURE__ */ jsx("span", { className: "heat__path", title: item.path, children: item.path }),
      /* @__PURE__ */ jsx("span", { className: "heat__track", children: /* @__PURE__ */ jsx("span", { className: "heat__fill", style: { width: `${item.score / max * 100}%` } }) })
    ] }, item.path)) })
  ] });
}
const report = JSON.parse(readFileSync(process.env.REPORT_JSON, "utf8"));
const html = renderToString(
  React.createElement(
    "div",
    null,
    React.createElement(Verdict, { score: report.score }),
    React.createElement(ScoreRing, { value: report.score.total }),
    React.createElement(Counts, { summary: report.score.summary }),
    React.createElement(DimensionBars, { dimensions: report.score.dimensions }),
    React.createElement(AiCard, { ai: report.ai, facts: report.facts }),
    React.createElement(Facts, { facts: report.facts, summary: report.score.summary }),
    React.createElement(Heatmap, { files: report.files_risk })
  )
);
const markers = {
  接入就绪度: html.includes("接入就绪度"),
  风险清单: html.includes("风险清单"),
  AI区块: html.includes("AI 接入建议"),
  文件热力图: html.includes("问题最集中的文件"),
  维度: html.includes("维度") ? true : html.includes("文档完整度"),
  事实计数: (html.match(/fact__title/g) || []).length
};
console.log("SSR_OK length=" + html.length);
console.log("markers=" + JSON.stringify(markers));
if (!markers.接入就绪度 || !markers.风险清单 || !markers.AI区块) {
  console.error("RENDER_INCOMPLETE");
  process.exit(1);
}
