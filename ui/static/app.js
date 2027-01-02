/* MacEwan BSc CS Degree Planner — Minimal Local UI client logic */
(function () {
  "use strict";

  const CATEGORY_LABELS = {
    completed: "Completed",
    in_progress: "In Progress",
    not_earned: "Not Earned",
    preparatory: "Prep (0 cr)",
    unknown: "Unknown",
    invalid_course: "Malformed",
    invalid_grade: "Invalid Grade",
    excluded_duplicate: "Excluded Dup",
  };

  const GROUP_LABELS = {
    major_core: "Major Core",
    supporting: "Supporting",
    major_stream: "Stream",
    major_depth: "Major Depth",
    breadth: "Breadth",
    degree_totals: "Degree Totals",
  };

  const state = {
    meta: null,
    demoTranscript: {},
    transcript: {},
    stream: "general",
    nextScope: "major",
    allowInProgress: false,
    includeInProgressCredits: false,
    committed: null,
    committedVersion: 0,
    pendingClears: [],
    lastCheckedCourse: null,
    filterText: "",
    lastReport: null,
    evalSeq: 0,
    evalAbort: null,
    checkSeq: 0,
    checkAbort: null,
  };

  const dom = {};

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [key, value] of Object.entries(attrs)) {
        if (value === null || value === undefined || value === false) continue;
        if (key === "className") {
          node.className = value;
        } else if (key === "text") {
          node.textContent = String(value);
        } else if (key === "dataset" && typeof value === "object") {
          for (const [dk, dv] of Object.entries(value)) {
            node.dataset[dk] = String(dv);
          }
        } else if (key.startsWith("on") && typeof value === "function") {
          node.addEventListener(key.slice(2).toLowerCase(), value);
        } else if (value === true) {
          node.setAttribute(key, "");
        } else {
          node.setAttribute(key, String(value));
        }
      }
    }
    if (children) {
      const list = Array.isArray(children) ? children : [children];
      for (const child of list) {
        if (child === null || child === undefined || child === false) continue;
        node.appendChild(
          typeof child === "string" || typeof child === "number"
            ? document.createTextNode(String(child))
            : child
        );
      }
    }
    return node;
  }

  function clearNode(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function normalizeCode(code) {
    const collapsed = String(code || "")
      .replace(/[\u2013\u2014\u2212]/g, "-")
      .replace(/\u00ad/g, "")
      .trim()
      .replace(/\s+/g, " ")
      .toUpperCase();
    return collapsed.replace(/^([A-Z]{3,4})(\d{3,4}(?:-\d+|[A-Z])?)$/, "$1 $2");
  }

  async function readJsonResponse(resp) {
    const rawText = await resp.text();
    let data = null;
    let parseError = null;
    if (rawText) {
      try {
        data = JSON.parse(rawText);
      } catch (err) {
        parseError = err;
      }
    }
    if (!resp.ok) {
      const msg =
        data && typeof data === "object" && typeof data.error === "string" && data.error
          ? data.error
          : `Request failed (HTTP ${resp.status})`;
      throw new Error(msg);
    }
    if (parseError || data === null || typeof data !== "object") {
      throw new Error(`Invalid JSON response (HTTP ${resp.status})`);
    }
    return data;
  }

  function normalizeGrade(grade) {
    return String(grade || "")
      .replace(/[\u2013\u2014\u2212]/g, "-")
      .replace(/\u00ad/g, "")
      .trim()
      .toUpperCase();
  }

  function formatCredits(num) {
    const n = Number(num || 0);
    return Number.isInteger(n) ? String(n) : n.toFixed(1).replace(/\.0$/, "");
  }

  function showError(target, message) {
    if (!message) {
      target.hidden = true;
      target.textContent = "";
      return;
    }
    target.textContent = message;
    target.hidden = false;
  }

  function cacheDom() {
    dom.streamSelect = document.getElementById("stream-select");
    dom.scopeSelect = document.getElementById("scope-select");
    dom.allowIpPrereq = document.getElementById("allow-ip-prereq");
    dom.includeIpCredits = document.getElementById("include-ip-credits");
    dom.errorBanner = document.getElementById("error-banner");
    dom.warningsStrip = document.getElementById("warnings-strip");

    dom.kpiCredits = document.getElementById("kpi-credits");
    dom.kpiCreditsBar = document.getElementById("kpi-credits-bar");
    dom.kpiCreditsSub = document.getElementById("kpi-credits-sub");
    dom.kpiScience = document.getElementById("kpi-science");
    dom.kpiScienceBar = document.getElementById("kpi-science-bar");
    dom.kpiScienceSub = document.getElementById("kpi-science-sub");
    dom.kpiCaps = document.getElementById("kpi-caps");
    dom.kpiGpaOverall = document.getElementById("kpi-gpa-overall");
    dom.kpiGpaMajor = document.getElementById("kpi-gpa-major");
    dom.kpiGpaSub = document.getElementById("kpi-gpa-sub");
    dom.kpiEligCount = document.getElementById("kpi-elig-count");
    dom.kpiManualCount = document.getElementById("kpi-manual-count");
    dom.kpiRemCount = document.getElementById("kpi-rem-count");
    dom.kpiProgramName = document.getElementById("kpi-program-name");

    dom.transcriptMeta = document.getElementById("transcript-meta");
    dom.transcriptList = document.getElementById("transcript-list");
    dom.addForm = document.getElementById("add-course-form");
    dom.addInput = document.getElementById("add-course-input");
    dom.addGrade = document.getElementById("add-grade-select");
    dom.addError = document.getElementById("add-form-error");
    dom.bulkInput = document.getElementById("bulk-input");
    dom.bulkApply = document.getElementById("btn-bulk-apply");
    dom.bulkError = document.getElementById("bulk-error");
    dom.btnResetDemo = document.getElementById("btn-reset-demo");
    dom.btnClearAll = document.getElementById("btn-clear-all");

    dom.checkForm = document.getElementById("check-course-form");
    dom.checkInput = document.getElementById("check-course-input");
    dom.checkError = document.getElementById("checker-error");
    dom.checkResult = document.getElementById("checker-result");

    dom.filterInput = document.getElementById("filter-input");
    dom.btnClearFilter = document.getElementById("btn-clear-filter");

    dom.eligibleCount = document.getElementById("eligible-count");
    dom.eligibleList = document.getElementById("eligible-list");
    dom.manualCount = document.getElementById("manual-count");
    dom.manualList = document.getElementById("manual-list");
    dom.remainingCount = document.getElementById("remaining-count");
    dom.remainingList = document.getElementById("remaining-list");
    dom.satisfiedSummary = document.getElementById("satisfied-summary");
    dom.satisfiedList = document.getElementById("satisfied-list");
    dom.ineligibleSummary = document.getElementById("ineligible-summary");
    dom.ineligibleList = document.getElementById("ineligible-list");

    dom.catalogDatalist = document.getElementById("catalog-courses");
  }

  function populateControlsFromMeta(meta) {
    clearNode(dom.streamSelect);
    for (const s of meta.streams) {
      dom.streamSelect.appendChild(el("option", { value: s.id, text: s.label }));
    }
    dom.streamSelect.value = state.stream;
    dom.scopeSelect.value = state.nextScope;

    clearNode(dom.addGrade);
    for (const g of meta.grades) {
      dom.addGrade.appendChild(el("option", { value: g, text: g }));
    }
    dom.addGrade.value = "B+";

    clearNode(dom.catalogDatalist);
    const frag = document.createDocumentFragment();
    for (const code of meta.catalog_courses) {
      frag.appendChild(el("option", { value: code }));
    }
    dom.catalogDatalist.appendChild(frag);
  }

  function matchesFilter(item, reqTitles, query) {
    if (!query) return true;
    const q = query.toLowerCase();
    if ((item.course_code || "").toLowerCase().includes(q)) return true;
    if ((item.raw_prerequisites || "").toLowerCase().includes(q)) return true;
    if ((item.reason || "").toLowerCase().includes(q)) return true;
    for (const text of item.manual_requirements || []) {
      if (String(text).toLowerCase().includes(q)) return true;
    }
    for (const text of item.missing || []) {
      if (String(text).toLowerCase().includes(q)) return true;
    }
    for (const rid of item.satisfies_requirements || []) {
      const title = reqTitles[rid] || rid;
      if (String(title).toLowerCase().includes(q)) return true;
    }
    return false;
  }

  function formatCountLabel(shown, total, hasFilter) {
    return hasFilter ? `${shown} / ${total}` : String(total);
  }

  function buildCourseCard(item, kind, reqTitles) {
    const isEligible = kind === "eligible";
    const isManual = kind === "manual";
    const cardClass = isEligible
      ? "course-card course-card-eligible"
      : isManual
        ? "course-card course-card-manual"
        : "course-card course-card-ineligible";

    const badges = [];
    if (isEligible) {
      badges.push(el("span", { className: "badge badge-eligible", text: "✓ ELIGIBLE" }));
      if (item.conditional) {
        badges.push(el("span", { className: "badge badge-conditional", text: "CONDITIONAL (IP)" }));
      }
    } else if (isManual) {
      badges.push(el("span", { className: "badge badge-manual", text: "⚠ MANUAL CHECK" }));
      if (item.status === "unknown") {
        badges.push(el("span", { className: "badge badge-sub-mixed", text: "Unknown course" }));
      } else if (item.manual_only_blocker) {
        badges.push(el("span", { className: "badge badge-sub-only", text: "Manual approval only" }));
      } else {
        badges.push(el("span", { className: "badge badge-sub-mixed", text: "Manual + missing prereqs" }));
      }
    } else {
      badges.push(el("span", { className: "badge badge-ineligible", text: "INELIGIBLE" }));
    }

    const bodyNodes = [];

    if (isManual && item.manual_requirements && item.manual_requirements.length > 0) {
      const reqList = el(
        "ul",
        { className: "manual-req-list" },
        item.manual_requirements.map((t) => el("li", { text: t }))
      );
      bodyNodes.push(
        el("div", { className: "card-detail-block" }, [
          el("span", { className: "card-label", text: "Manual check:" }),
          reqList,
        ])
      );
    }

    if (item.missing && item.missing.length > 0 && !isEligible) {
      bodyNodes.push(
        el("div", {
          className: "missing-text",
          text: `Missing: ${item.missing.join("; ")}`,
        })
      );
    }

    if (isEligible && item.conditional && item.in_progress && item.in_progress.length > 0) {
      bodyNodes.push(
        el("div", {
          className: "card-detail-block",
          text: `Depends on IP: ${item.in_progress.join(", ")}`,
        })
      );
    }

    const reqIds = item.satisfies_requirements || [];
    if (reqIds.length > 0) {
      const visibleIds = reqIds.slice(0, 4);
      const chips = visibleIds.map((rid) =>
        el("span", { className: "req-chip", text: reqTitles[rid] || rid })
      );
      if (reqIds.length > visibleIds.length) {
        chips.push(
          el("span", { className: "req-more-note", text: `+${reqIds.length - visibleIds.length} more` })
        );
      }
      bodyNodes.push(el("div", { className: "chip-row" }, chips));
    }

    if (item.raw_prerequisites && item.raw_prerequisites !== "N/A") {
      bodyNodes.push(
        el("div", {
          className: "prereq-raw",
          text: `Prereq: ${item.raw_prerequisites}`,
        })
      );
    } else if (item.raw_prerequisites === "N/A") {
      bodyNodes.push(el("div", { className: "prereq-raw", text: "Prereq: None listed" }));
    }

    return el(
      "article",
      { className: cardClass, dataset: { courseCode: item.course_code } },
      [
        el("div", { className: "course-card-top" }, [
          el("span", { className: "course-code-title", text: item.course_code }),
          el("div", { className: "badge-row" }, badges),
        ]),
        ...bodyNodes,
      ]
    );
  }

  function renderKPIs(report) {
    const cr = report.credits;
    const target = Number(report.program.target_credits || 120);
    const appPct = Math.min(100, Math.max(0, (cr.applicable / target) * 100));
    dom.kpiCredits.textContent = `${formatCredits(cr.applicable)} / ${formatCredits(target)}`;
    dom.kpiCreditsBar.style.width = `${appPct.toFixed(1)}%`;
    dom.kpiCreditsSub.textContent = `${formatCredits(cr.remaining)} cr remaining${cr.in_progress > 0 ? ` · ${formatCredits(cr.in_progress)} cr IP` : ""}`;

    const sciReq = Number(cr.science_required || 72);
    const sciPct = Math.min(100, Math.max(0, (cr.science_earned / sciReq) * 100));
    dom.kpiScience.textContent = `${formatCredits(cr.science_earned)} / ${formatCredits(sciReq)}`;
    dom.kpiScienceBar.style.width = `${sciPct.toFixed(1)}%`;
    dom.kpiScienceSub.textContent =
      cr.science_earned >= sciReq
        ? "Science minimum met"
        : `${formatCredits(sciReq - cr.science_earned)} cr needed`;

    clearNode(dom.kpiCaps);
    dom.kpiCaps.appendChild(
      el("div", null, [
        el("span", { text: "Junior" }),
        el("strong", { text: `${formatCredits(cr.junior_earned)}/${formatCredits(cr.junior_cap)}` }),
      ])
    );
    dom.kpiCaps.appendChild(
      el("div", null, [
        el("span", { text: "Major" }),
        el("strong", { text: `${formatCredits(cr.major_earned)}/${formatCredits(cr.major_cap)}` }),
      ])
    );
    dom.kpiCaps.appendChild(
      el("div", null, [
        el("span", { text: "Transfer" }),
        el("strong", { text: `${formatCredits(cr.transfer_earned)}/${formatCredits(cr.transfer_cap)}` }),
      ])
    );

    const gpa = report.gpa;
    dom.kpiGpaOverall.textContent = gpa.overall !== null ? gpa.overall.toFixed(2) : "N/A";
    dom.kpiGpaMajor.textContent = gpa.major !== null ? gpa.major.toFixed(2) : "N/A";
    dom.kpiGpaSub.textContent = `Graded: ${formatCredits(gpa.overall_graded_credits)} cr overall · ${formatCredits(gpa.major_graded_credits)} cr major`;

    const counts = report.next_courses.counts;
    dom.kpiEligCount.textContent = String(counts.eligible);
    dom.kpiManualCount.textContent = String(counts.check_manually);
    dom.kpiRemCount.textContent = String(report.remaining.length);
    dom.kpiProgramName.textContent = report.program.name;
  }

  function renderWarnings(warnings) {
    clearNode(dom.warningsStrip);
    if (!warnings || warnings.length === 0) {
      dom.warningsStrip.hidden = true;
      return;
    }
    for (const msg of warnings) {
      dom.warningsStrip.appendChild(el("span", { className: "warning-pill", text: msg }));
    }
    dom.warningsStrip.hidden = false;
  }

  function renderTranscript(entries) {
    const earnedCount = entries.filter((e) => e.category === "completed").length;
    dom.transcriptMeta.textContent = `${entries.length} entered · ${earnedCount} earned`;
    clearNode(dom.transcriptList);

    if (entries.length === 0) {
      dom.transcriptList.appendChild(
        el("li", { className: "empty-state", text: "No courses entered yet. Add a course above or click Reset demo." })
      );
      return;
    }

    const grades = state.meta ? state.meta.grades : [];
    for (const entry of entries) {
      const gradeChoices = grades.includes(entry.grade)
        ? grades
        : [entry.grade, ...grades];
      const select = el(
        "select",
        {
          className: "tx-grade-select",
          "aria-label": `Grade for ${entry.course_code}`,
          onChange: () => {
            state.transcript = { ...state.transcript, [entry.course_code]: select.value };
            runEvaluate();
          },
        },
        gradeChoices.map((g) => el("option", { value: g, text: g, selected: g === entry.grade }))
      );

      const removeBtn = el("button", {
        type: "button",
        className: "btn-remove",
        text: "×",
        title: `Remove ${entry.course_code}`,
        "aria-label": `Remove ${entry.course_code}`,
        onClick: () => {
          const next = { ...state.transcript };
          delete next[entry.course_code];
          state.transcript = next;
          runEvaluate();
        },
      });

      const catLabel = CATEGORY_LABELS[entry.category] || entry.category;
      const creditLabel = entry.credits > 0 ? `${formatCredits(entry.credits)} cr` : "0 cr";

      dom.transcriptList.appendChild(
        el("li", { className: "transcript-row", dataset: { courseCode: entry.course_code } }, [
          el("div", { className: "tx-code-wrap" }, [
            el("span", { className: "tx-code", text: entry.course_code }),
            el("span", { className: "tx-credits", text: creditLabel }),
          ]),
          el("span", { className: `cat-badge cat-${entry.category}`, text: catLabel }),
          select,
          removeBtn,
        ])
      );
    }
  }

  function renderRequirementCard(req, isSatisfied) {
    const reqCredits = Number(req.required_credits || 0);
    const earnedCredits = Number(req.earned_credits || 0);
    const ratioText =
      reqCredits > 0
        ? `${formatCredits(earnedCredits)} / ${formatCredits(reqCredits)} cr`
        : req.gpa !== undefined
          ? `${req.gpa !== null ? req.gpa.toFixed(2) : "N/A"} / ${Number(req.required_gpa || 2).toFixed(1)}`
          : isSatisfied
            ? "Done"
            : "Pending";
    const pct = reqCredits > 0 ? Math.min(100, (earnedCredits / reqCredits) * 100) : isSatisfied ? 100 : 0;

    const previewPool = isSatisfied
      ? req.matched_courses || []
      : req.missing_courses && req.missing_courses.length > 0
        ? req.missing_courses
        : req.candidate_courses || [];
    const maxPreview = 6;
    const pills = previewPool.slice(0, maxPreview).map((code) =>
      el("button", {
        type: "button",
        className: "course-pill-btn",
        text: code,
        title: `Check prerequisites for ${code}`,
        onClick: () => {
          dom.checkInput.value = code;
          runCanTake(code);
          dom.checkInput.focus();
        },
      })
    );
    if (previewPool.length > maxPreview) {
      pills.push(
        el("span", { className: "req-more-note", text: `+${previewPool.length - maxPreview} more` })
      );
    }

    return el(
      "article",
      { className: isSatisfied ? "req-card req-card-satisfied" : "req-card" },
      [
        el("div", { className: "req-card-top" }, [
          el("span", { className: "req-group-tag", text: GROUP_LABELS[req.group] || req.group }),
          el("span", { className: "req-ratio", text: ratioText }),
        ]),
        el("div", { className: "req-title", text: req.title }),
        el("div", { className: "req-bar", "aria-hidden": "true" }, [
          el("div", { className: "req-bar-fill", style: `width:${pct.toFixed(1)}%` }),
        ]),
        pills.length > 0 ? el("div", { className: "course-pills" }, pills) : null,
      ]
    );
  }

  function renderNextCoursesAndRequirements(report) {
    const reqTitles = report.requirement_titles || {};
    const query = state.filterText.trim();
    const hasFilter = query.length > 0;

    const next = report.next_courses;
    const eligShown = next.eligible.filter((c) => matchesFilter(c, reqTitles, query));
    const manualShown = next.check_manually.filter((c) => matchesFilter(c, reqTitles, query));
    const ineligShown = next.ineligible.filter((c) => matchesFilter(c, reqTitles, query));

    dom.eligibleCount.textContent = formatCountLabel(eligShown.length, next.eligible.length, hasFilter);
    clearNode(dom.eligibleList);
    if (eligShown.length === 0) {
      dom.eligibleList.appendChild(
        el("div", {
          className: "empty-state",
          text: hasFilter ? "No eligible courses match this filter." : "No eligible next courses in this scope.",
        })
      );
    } else {
      for (const item of eligShown) {
        dom.eligibleList.appendChild(buildCourseCard(item, "eligible", reqTitles));
      }
    }

    dom.manualCount.textContent = formatCountLabel(manualShown.length, next.check_manually.length, hasFilter);
    clearNode(dom.manualList);
    if (manualShown.length === 0) {
      dom.manualList.appendChild(
        el("div", {
          className: "empty-state",
          text: hasFilter ? "No manual-check courses match this filter." : "No manual-check courses in this scope.",
        })
      );
    } else {
      for (const item of manualShown) {
        dom.manualList.appendChild(buildCourseCard(item, "manual", reqTitles));
      }
    }

    dom.ineligibleSummary.textContent = `Ineligible Next Courses (${formatCountLabel(ineligShown.length, next.ineligible.length, hasFilter)})`;
    clearNode(dom.ineligibleList);
    if (ineligShown.length === 0) {
      dom.ineligibleList.appendChild(
        el("div", {
          className: "empty-state",
          text: hasFilter ? "No ineligible courses match this filter." : "No ineligible courses in this scope.",
        })
      );
    } else {
      for (const item of ineligShown) {
        dom.ineligibleList.appendChild(buildCourseCard(item, "ineligible", reqTitles));
      }
    }

    dom.remainingCount.textContent = String(report.remaining.length);
    clearNode(dom.remainingList);
    if (report.remaining.length === 0) {
      dom.remainingList.appendChild(
        el("div", { className: "empty-state", text: "All tracked degree requirements satisfied." })
      );
    } else {
      for (const req of report.remaining) {
        dom.remainingList.appendChild(renderRequirementCard(req, false));
      }
    }

    dom.satisfiedSummary.textContent = `Satisfied Requirements (${report.satisfied.length})`;
    clearNode(dom.satisfiedList);
    for (const req of report.satisfied) {
      dom.satisfiedList.appendChild(renderRequirementCard(req, true));
    }
  }

  function clearCheckResult() {
    clearNode(dom.checkResult);
    dom.checkResult.hidden = true;
    delete dom.checkResult.dataset.courseCode;
    delete dom.checkResult.dataset.committedVersion;
  }

  function renderReport(report) {
    state.lastReport = report;
    renderKPIs(report);
    renderWarnings(report.warnings);
    renderTranscript(report.transcript_entries || []);
    renderNextCoursesAndRequirements(report);
    if (state.lastCheckedCourse) {
      runCanTake(state.lastCheckedCourse);
    }
  }

  function syncControlsToState() {
    dom.streamSelect.value = state.stream;
    dom.scopeSelect.value = state.nextScope;
    dom.allowIpPrereq.checked = state.allowInProgress;
    dom.includeIpCredits.checked = state.includeInProgressCredits;
  }

  function restoreCommittedState() {
    if (state.committed) {
      state.transcript = { ...state.committed.transcript };
      state.stream = state.committed.stream;
      state.nextScope = state.committed.nextScope;
      state.allowInProgress = state.committed.allowInProgress;
      state.includeInProgressCredits = state.committed.includeInProgressCredits;
      syncControlsToState();
      renderTranscript(state.committed.report.transcript_entries || []);
    }
    state.pendingClears = [];
  }

  async function runEvaluate() {
    state.checkSeq += 1;
    if (state.checkAbort) {
      state.checkAbort.abort();
      state.checkAbort = null;
    }

    const seq = ++state.evalSeq;
    if (state.evalAbort) {
      state.evalAbort.abort();
    }
    const controller = new AbortController();
    state.evalAbort = controller;
    document.body.dataset.loading = "true";
    showError(dom.errorBanner, "");

    const reqStream = state.stream;
    const reqScope = state.nextScope;
    const reqAllowIp = state.allowInProgress;
    const reqIncludeIpCredits = state.includeInProgressCredits;

    try {
      const resp = await fetch("/api/evaluate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          transcript: state.transcript,
          stream: reqStream,
          next_scope: reqScope,
          allow_in_progress: reqAllowIp,
          include_in_progress_credits: reqIncludeIpCredits,
        }),
        signal: controller.signal,
      });
      const data = await readJsonResponse(resp);
      if (seq !== state.evalSeq) return null;

      const opts = data.options || {};
      const committedTranscript = { ...data.normalized_transcript };
      const committedStream = opts.stream ?? reqStream;
      const committedScope = opts.next_scope ?? reqScope;
      const committedAllowIp = opts.allow_in_progress ?? reqAllowIp;
      const committedIncludeIpCredits = opts.include_in_progress_credits ?? reqIncludeIpCredits;

      state.transcript = { ...committedTranscript };
      state.stream = committedStream;
      state.nextScope = committedScope;
      state.allowInProgress = committedAllowIp;
      state.includeInProgressCredits = committedIncludeIpCredits;
      state.committed = {
        transcript: committedTranscript,
        stream: committedStream,
        nextScope: committedScope,
        allowInProgress: committedAllowIp,
        includeInProgressCredits: committedIncludeIpCredits,
        report: data,
      };
      state.committedVersion += 1;
      document.body.dataset.ready = "true";
      syncControlsToState();

      for (const pending of state.pendingClears) {
        if (pending.node.value === pending.value) {
          pending.node.value = "";
        }
      }
      state.pendingClears = [];

      renderReport(data);
      return true;
    } catch (err) {
      if (err && err.name === "AbortError") return null;
      if (seq !== state.evalSeq) return null;
      restoreCommittedState();
      if (!state.committed) {
        document.body.dataset.ready = "error";
      }
      if (!state.checkAbort && state.lastCheckedCourse) {
        const checkSynced =
          !dom.checkResult.hidden &&
          dom.checkResult.dataset.courseCode === state.lastCheckedCourse &&
          dom.checkResult.dataset.committedVersion === String(state.committedVersion);
        if (!checkSynced) {
          clearCheckResult();
          state.lastCheckedCourse = null;
        }
      }
      showError(dom.errorBanner, err && err.message ? err.message : "Failed to evaluate transcript.");
      return false;
    } finally {
      if (seq === state.evalSeq) {
        document.body.dataset.loading = "false";
      }
    }
  }

  async function runCanTake(rawCourse) {
    const course = normalizeCode(rawCourse);
    if (!course) {
      state.lastCheckedCourse = null;
      state.checkSeq += 1;
      if (state.checkAbort) {
        state.checkAbort.abort();
        state.checkAbort = null;
      }
      clearCheckResult();
      showError(dom.checkError, "Enter a course code to check.");
      return;
    }
    state.lastCheckedCourse = course;
    showError(dom.checkError, "");
    const seq = ++state.checkSeq;
    if (state.checkAbort) {
      state.checkAbort.abort();
    }
    const controller = new AbortController();
    state.checkAbort = controller;

    const src = state.committed || state;
    const checkVersion = state.committedVersion;

    try {
      const resp = await fetch("/api/can-take", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          course_code: course,
          transcript: src.transcript,
          stream: src.stream,
          allow_in_progress: src.allowInProgress,
        }),
        signal: controller.signal,
      });
      const data = await readJsonResponse(resp);
      if (seq !== state.checkSeq) return;
      clearNode(dom.checkResult);
      const kind =
        data.status === "eligible"
          ? "eligible"
          : data.status === "check_manually" || data.status === "unknown"
            ? "manual"
            : "ineligible";
      const reqTitles = state.lastReport ? state.lastReport.requirement_titles || {} : {};
      const card = buildCourseCard(data, kind, reqTitles);
      card.appendChild(
        el("div", { className: "card-detail-block", text: `Status: ${data.display_status}` })
      );
      if (data.already_completed && data.taken_grade) {
        card.appendChild(
          el("div", {
            className: "card-detail-block",
            text: `Already completed (Grade: ${data.taken_grade})`,
          })
        );
      } else if (data.taken_grade) {
        card.appendChild(
          el("div", {
            className: "card-detail-block",
            text: `On transcript (Grade: ${data.taken_grade})`,
          })
        );
      }
      if (data.reason) {
        card.appendChild(
          el("div", { className: "prereq-raw", text: data.reason })
        );
      }
      dom.checkResult.dataset.courseCode = data.course_code;
      dom.checkResult.dataset.committedVersion = String(checkVersion);
      state.lastCheckedCourse = data.course_code;
      dom.checkResult.appendChild(card);
      dom.checkResult.hidden = false;
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (seq !== state.checkSeq) return;
      state.lastCheckedCourse = null;
      clearCheckResult();
      showError(dom.checkError, err && err.message ? err.message : "Failed to check course.");
    } finally {
      if (seq === state.checkSeq) {
        state.checkAbort = null;
      }
    }
  }

  function parseBulkPaste(text) {
    const tokens = String(text || "")
      .split(/[\n,;]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (tokens.length === 0) {
      return { error: "Paste at least one course and grade (e.g. CMPT 395 A-)." };
    }
    const parsed = {};
    for (const token of tokens) {
      const cleanedToken = token
        .replace(/[\u2013\u2014\u2212]/g, "-")
        .replace(/\u00ad/g, "")
        .trim();
      const m = cleanedToken.match(
        /^([A-Za-z]{3,4}\s*\d{3,4}(?:-\d+|[A-Za-z])?)(?:\s*[:=]\s*|\s+-\s+|\s+)([A-Za-z0-9][A-Za-z0-9+\-]*)$/
      );
      if (!m) {
        return { error: `Could not parse entry "${token}". Use format "CMPT 395 A-".` };
      }
      const code = normalizeCode(m[1]);
      const grade = normalizeGrade(m[2]);
      if (Object.prototype.hasOwnProperty.call(parsed, code) && parsed[code] !== grade) {
        return { error: `Conflicting duplicate grades for ${code}: ${parsed[code]} vs ${grade}.` };
      }
      parsed[code] = grade;
    }
    return { entries: parsed };
  }

  function bindEvents() {
    dom.streamSelect.addEventListener("change", () => {
      state.stream = dom.streamSelect.value;
      runEvaluate();
    });

    dom.scopeSelect.addEventListener("change", () => {
      state.nextScope = dom.scopeSelect.value;
      runEvaluate();
    });

    dom.allowIpPrereq.addEventListener("change", () => {
      state.allowInProgress = dom.allowIpPrereq.checked;
      runEvaluate();
    });

    dom.includeIpCredits.addEventListener("change", () => {
      state.includeInProgressCredits = dom.includeIpCredits.checked;
      runEvaluate();
    });

    dom.addForm.addEventListener("submit", (event) => {
      event.preventDefault();
      const code = normalizeCode(dom.addInput.value);
      const grade = normalizeGrade(dom.addGrade.value);
      if (!code) {
        showError(dom.addError, "Enter a course code (e.g. CMPT 395).");
        return;
      }
      showError(dom.addError, "");
      state.transcript = { ...state.transcript, [code]: grade };
      state.pendingClears.push({ node: dom.addInput, value: dom.addInput.value });
      runEvaluate();
    });

    dom.bulkApply.addEventListener("click", () => {
      const res = parseBulkPaste(dom.bulkInput.value);
      if (res.error) {
        showError(dom.bulkError, res.error);
        return;
      }
      showError(dom.bulkError, "");
      state.transcript = { ...state.transcript, ...res.entries };
      state.pendingClears.push({ node: dom.bulkInput, value: dom.bulkInput.value });
      runEvaluate();
    });

    dom.btnResetDemo.addEventListener("click", () => {
      showError(dom.addError, "");
      showError(dom.bulkError, "");
      state.pendingClears = [];
      state.transcript = { ...state.demoTranscript };
      runEvaluate();
    });

    dom.btnClearAll.addEventListener("click", () => {
      showError(dom.addError, "");
      showError(dom.bulkError, "");
      state.pendingClears = [];
      state.transcript = {};
      runEvaluate();
    });

    dom.checkForm.addEventListener("submit", (event) => {
      event.preventDefault();
      runCanTake(dom.checkInput.value);
    });

    dom.filterInput.addEventListener("input", () => {
      state.filterText = dom.filterInput.value;
      dom.btnClearFilter.hidden = state.filterText.trim().length === 0;
      if (state.lastReport) {
        renderNextCoursesAndRequirements(state.lastReport);
      }
    });

    dom.btnClearFilter.addEventListener("click", () => {
      dom.filterInput.value = "";
      state.filterText = "";
      dom.btnClearFilter.hidden = true;
      if (state.lastReport) {
        renderNextCoursesAndRequirements(state.lastReport);
      }
      dom.filterInput.focus();
    });
  }

  async function init() {
    cacheDom();
    bindEvents();
    try {
      const resp = await fetch("/api/meta");
      const meta = await readJsonResponse(resp);
      state.meta = meta;
      state.demoTranscript = { ...meta.demo_transcript };
      state.transcript = { ...meta.demo_transcript };
      state.stream = meta.default_stream || "general";
      state.nextScope = meta.default_scope || "major";
      populateControlsFromMeta(meta);
      await runEvaluate();
    } catch (err) {
      showError(dom.errorBanner, err && err.message ? err.message : "Failed to initialize UI.");
      document.body.dataset.ready = "error";
    }
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = {
      normalizeCode,
      normalizeGrade,
      parseBulkPaste,
      readJsonResponse,
      matchesFilter,
      formatCountLabel,
    };
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", init);
    } else {
      init();
    }
  }
})();
