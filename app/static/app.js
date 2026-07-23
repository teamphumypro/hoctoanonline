(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  function uid(prefix = "id") {
    return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
  }

  let mathjaxQueue = Promise.resolve();
  function typeset(container) {
    if (!container) return;
    mathjaxQueue = mathjaxQueue.then(() => {
      if (window.MathJax && window.MathJax.typesetPromise) {
        return window.MathJax.typesetPromise([container]).catch(() => {});
      }
      return new Promise(resolve => {
        const wait = () => {
          if (window.MathJax && window.MathJax.typesetPromise) {
            window.MathJax.typesetPromise([container]).catch(() => {}).then(resolve);
          } else {
            setTimeout(wait, 150);
          }
        };
        wait();
      });
    });
  }

  function textOf(node) {
    return (node.innerText || node.textContent || "").replace(/\u00a0/g, " ").trim();
  }

  function normalizeQuestionType(sectionTitle, choices, bodyText) {
    const haystack = `${sectionTitle} ${bodyText}`.toLowerCase();
    if (/đúng[\s/-]*sai|true[\s/-]*false/.test(haystack)) return "true_false";
    if (/điền|fill\s*blank|trả lời ngắn/.test(haystack)) return "fill_blank";
    if (/tự luận|essay/.test(haystack)) return "essay";
    if (choices.length >= 2) return "multiple_choice";
    return "essay";
  }

  function htmlToAST(editor) {
    const children = [];
    [...editor.childNodes].forEach((node) => {
      if (node.nodeType === Node.TEXT_NODE) {
        const value = node.textContent.trim();
        if (value) children.push({ id: uid("block"), type: "paragraph", text: value, html: value });
        return;
      }

      if (node.nodeType !== Node.ELEMENT_NODE) return;
      const tag = node.tagName.toLowerCase();
      const media = [...node.querySelectorAll("img, math-field, .math-block")].map(item => {
        if (item.matches("img")) {
          return {
            type: "image",
            src: item.getAttribute("src") || "",
            alt: item.getAttribute("alt") || "",
            missing: item.dataset.wordMissing === "1" || item.classList.contains("word-media-missing"),
          };
        }
        return {
          type: "equation",
          latex: item.dataset.latex || item.value || item.getAttribute("value") || "",
        };
      });

      if (node.matches(".math-block") || tag === "math-field") {
        children.push({
          id: uid("block"),
          type: "equation",
          latex: node.dataset.latex || node.value || node.getAttribute("value") || "",
          html: node.outerHTML,
        });
      } else if (tag === "img") {
        children.push({
          id: uid("block"),
          type: "image",
          src: node.getAttribute("src") || "",
          alt: node.getAttribute("alt") || "",
          missing: node.dataset.wordMissing === "1" || node.classList.contains("word-media-missing"),
          html: node.outerHTML,
        });
      } else if (tag === "table") {
        const rows = [...node.rows].map(row => [...row.cells].map(cell => cell.innerHTML));
        children.push({ id: uid("block"), type: "table", rows, media, html: node.outerHTML, text: textOf(node) });
      } else {
        children.push({
          id: uid("block"),
          type: /^h[1-6]$/.test(tag) ? "heading" : "paragraph",
          level: /^h[1-6]$/.test(tag) ? Number(tag[1]) : undefined,
          text: textOf(node),
          media,
          html: node.outerHTML,
        });
      }
    });

    return { type: "document", version: 2, children };
  }

  async function uploadClipboardImage(blob, index) {
    const form = new FormData();
    const extension = blob.type.includes("jpeg") ? "jpg" : (blob.type.split("/")[1] || "png");
    form.append("file", blob, `clipboard-${index}.${extension}`);
    const response = await fetch("/api/media", { method: "POST", body: form });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Không thể tải ảnh clipboard");
    return result.url;
  }

  function insertHtmlAtSelection(html) {
    document.execCommand("insertHTML", false, html);
  }

  async function handleWordPaste(event, editor, onFinished) {
    const clipboard = event.clipboardData;
    if (!clipboard) return;

    const htmlValue = clipboard.getData("text/html");
    const textValue = clipboard.getData("text/plain");
    const imageItems = [...clipboard.items].filter(item => item.kind === "file" && item.type.startsWith("image/"));

    if (!htmlValue && !imageItems.length) return;
    event.preventDefault();

    const uploadedUrls = [];
    for (let index = 0; index < imageItems.length; index += 1) {
      const blob = imageItems[index].getAsFile();
      if (blob) uploadedUrls.push(await uploadClipboardImage(blob, index));
    }

    let normalized = htmlValue || `<p>${(textValue || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/\n/g, "</p><p>")}</p>`;
    normalized = normalized.replace(/<v:imagedata\b([^>]*?)src=["']([^"']+)["']([^>]*)\/?\s*>/gi, '<img src="$2" data-word-vml="1">');

    const wrapper = document.createElement("div");
    wrapper.innerHTML = normalized;
    const images = [...wrapper.querySelectorAll("img")];
    let uploadedIndex = 0;
    let missingCount = 0;

    for (const image of images) {
      const src = (image.getAttribute("src") || "").trim();
      const isLocal = /^(file:|cid:|blob:|mhtml:)/i.test(src) || !src;
      if (isLocal && uploadedUrls[uploadedIndex]) {
        image.src = uploadedUrls[uploadedIndex++];
        image.removeAttribute("data-word-missing");
      } else if (isLocal) {
        missingCount += 1;
        image.removeAttribute("src");
        image.classList.add("word-media-missing");
        image.dataset.wordMissing = "1";
        image.alt = "MathType/hình từ Word chưa được truyền qua clipboard";
        const placeholder = document.createElement("span");
        placeholder.className = "word-media-placeholder";
        placeholder.contentEditable = "false";
        placeholder.textContent = "[Thiếu MathType/hình – hãy nhập file DOCX gốc]";
        image.replaceWith(placeholder);
      }
    }

    editor.focus();
    insertHtmlAtSelection(wrapper.innerHTML);
    onFinished?.();

    const warning = document.querySelector("#paste-warning");
    if (warning) {
      if (missingCount) {
        warning.hidden = false;
        warning.innerHTML = `<strong>Clipboard Word thiếu ${missingCount} đối tượng MathType/hình.</strong> Bấm <b>Nhập Word/PDF/Ảnh</b> và chọn file DOCX gốc để LibreOffice phục hồi các đối tượng này.`;
      } else {
        warning.hidden = true;
      }
    }
  }

  function parseASTToQuestions(ast) {
    const sections = [];
    let currentSection = {
      id: uid("section"),
      title: "Nội dung đề",
      order: 1,
      questions: [],
    };
    sections.push(currentSection);

    let currentQuestion = null;

    const sectionPattern = /^(phần|part)\s*([ivxlcdm\d]+)[\.\:\-\s]*(.*)$/i;
    const questionPattern = /^(câu|question)\s*(\d+)[\.\:\-\s]*(.*)$/i;
    const choicePattern = /^([A-H])[\.\)\:\-]\s*(.*)$/i;

    function finishQuestion() {
      if (!currentQuestion) return;
      currentQuestion.type = normalizeQuestionType(
        currentSection.title,
        currentQuestion.options,
        currentQuestion.plain_text
      );
      currentSection.questions.push(currentQuestion);
      currentQuestion = null;
    }

    for (const block of ast.children || []) {
      const plain = (block.text || "").trim();

      if (block.type === "equation" || block.type === "image" || block.type === "table") {
        if (currentQuestion) {
          currentQuestion.content.push(block);
          currentQuestion.html += block.html || "";
        }
        continue;
      }

      if (!plain) continue;

      const sectionMatch = plain.match(sectionPattern);
      if (sectionMatch) {
        finishQuestion();
        currentSection = {
          id: uid("section"),
          title: plain,
          order: sections.length + 1,
          questions: [],
        };
        sections.push(currentSection);
        continue;
      }

      const questionMatch = plain.match(questionPattern);
      if (questionMatch) {
        finishQuestion();
        currentQuestion = {
          id: uid("question"),
          number: Number(questionMatch[2]),
          type: "essay",
          points: 1,
          content: [],
          html: "",
          plain_text: "",
          options: [],
          answer: "",
          solution_html: "",
          rubric: [],
        };

        const rest = questionMatch[3]?.trim();
        if (rest) {
          currentQuestion.content.push({ ...block, text: rest, html: `<p>${rest}</p>` });
          currentQuestion.html += `<p>${rest}</p>`;
          currentQuestion.plain_text += ` ${rest}`;
        }
        continue;
      }

      const choiceMatch = plain.match(choicePattern);
      if (choiceMatch && currentQuestion) {
        currentQuestion.options.push({
          id: uid("option"),
          key: choiceMatch[1].toUpperCase(),
          html: choiceMatch[2] || "",
        });
        continue;
      }

      if (currentQuestion) {
        currentQuestion.content.push(block);
        currentQuestion.html += block.html || `<p>${plain}</p>`;
        currentQuestion.plain_text += ` ${plain}`;
      }
    }

    finishQuestion();

    const nonEmptySections = sections.filter(s => s.questions.length || s.title !== "Nội dung đề");
    return nonEmptySections.length ? nonEmptySections : sections;
  }

  function flattenQuestions(sections) {
    return sections.flatMap(section => section.questions.map(question => ({
      ...question,
      section_id: section.id,
      section_title: section.title,
    })));
  }

  function buildExamState(initial) {
    return {
      id: initial.id || null,
      title: initial.title || "",
      description: initial.description || "",
      duration_minutes: initial.duration_minutes || 45,
      document_html: initial.document_html || "",
      ast: initial.ast || { type: "document", version: 1, children: [] },
      sections: [],
      questions: initial.questions || [],
      published: Boolean(initial.published),
      show_solutions: initial.show_solutions !== false,
      selected_question_id: null,
    };
  }

  function setupEditorPage() {
    const dataNode = $("#exam-data");
    if (!dataNode) return;

    let initial = {};
    try { initial = JSON.parse(dataNode.textContent || "{}"); } catch {}
    const state = buildExamState(initial);

    const documentEditor = $("#document-editor");
    const astPreview = $("#ast-preview");
    const questionList = $("#question-editor-list");
    const treeList = $("#question-tree-list");

    if (state.document_html) documentEditor.innerHTML = state.document_html;
    typeset(documentEditor);

    if (state.questions.length) {
      const grouped = {};
      state.questions.forEach(q => {
        const section = q.section_title || "Nội dung đề";
        grouped[section] ||= [];
        grouped[section].push(q);
      });
      state.sections = Object.entries(grouped).map(([title, questions], index) => ({
        id: questions[0]?.section_id || uid("section"),
        title,
        order: index + 1,
        questions,
      }));
      state.selected_question_id = state.questions[0]?.id || null;
    }

    function refreshAST() {
      state.document_html = documentEditor.innerHTML;
      state.ast = htmlToAST(documentEditor);
      astPreview.textContent = JSON.stringify(state.ast, null, 2);
    }

    function setMode(mode) {
      $$(".mode-tab").forEach(btn => btn.classList.toggle("active", btn.dataset.mode === mode));
      $("#document-mode").classList.toggle("active", mode === "document");
      $("#questions-mode").classList.toggle("active", mode === "questions");
    }

    $$(".mode-tab").forEach(btn => btn.addEventListener("click", () => setMode(btn.dataset.mode)));
    $("#back-document").addEventListener("click", () => setMode("document"));

    documentEditor.addEventListener("input", refreshAST);
    documentEditor.addEventListener("paste", event => {
      handleWordPaste(event, documentEditor, refreshAST).catch(error => {
        console.error(error);
        alert(error.message || "Không thể xử lý nội dung dán từ Word");
      });
    });

    $$("[data-cmd]").forEach(btn => btn.addEventListener("click", () => {
      document.execCommand(btn.dataset.cmd, false);
      documentEditor.focus();
      refreshAST();
    }));

    $("#insert-table").addEventListener("click", () => {
      const table = `<table><tbody><tr><td>Ô 1</td><td>Ô 2</td></tr><tr><td>Ô 3</td><td>Ô 4</td></tr></tbody></table><p><br></p>`;
      document.execCommand("insertHTML", false, table);
      refreshAST();
    });

    $("#insert-image").addEventListener("click", () => {
      const url = prompt("Dán URL hình ảnh:");
      if (url) document.execCommand("insertImage", false, url);
      refreshAST();
    });

    let activeContentEditor = null;
    const dialog = $("#math-dialog");
    const mathField = $("#math-field");

    function openMath(target) {
      activeContentEditor = target;
      dialog.classList.remove("hidden");
      setTimeout(() => mathField.focus(), 50);
    }

    $("#insert-math").addEventListener("click", () => openMath(documentEditor));
    $$(".dialog-close").forEach(btn => btn.addEventListener("click", () => dialog.classList.add("hidden")));
    $$(".math-presets button").forEach(btn => btn.addEventListener("click", () => {
      mathField.executeCommand(["insert", btn.dataset.latex]);
      mathField.focus();
    }));

    $("#confirm-math").addEventListener("click", () => {
      const latex = mathField.value || "";
      if (!latex || !activeContentEditor) return;
      activeContentEditor.focus();
      const block = `<span class="math-block" contenteditable="false" data-latex="${latex.replace(/"/g, "&quot;")}"><math-field read-only value="${latex.replace(/"/g, "&quot;")}"></math-field></span>&nbsp;`;
      document.execCommand("insertHTML", false, block);
      mathField.value = "";
      dialog.classList.add("hidden");
      if (activeContentEditor === documentEditor) refreshAST();
    });

    $("#import-file").addEventListener("change", async (event) => {
      const file = event.target.files[0];
      if (!file) return;
      const form = new FormData();
      form.append("file", file);
      event.target.disabled = true;
      try {
        const response = await fetch("/api/import", { method: "POST", body: form });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || "Không thể nhập file");
        documentEditor.innerHTML = result.document_html;
        refreshAST();
        typeset(documentEditor);
      } catch (error) {
        alert(error.message);
      } finally {
        event.target.disabled = false;
        event.target.value = "";
      }
    });

    function mapServerQuestionType(serverType) {
      if (serverType === "type_true_false") return "true_false";
      if (serverType === "type_single_choice") return "multiple_choice";
      return "essay";
    }

    function mapServerQuestions(serverQuestions) {
      return serverQuestions.map(q => {
        const options = (q.answers || []).map((a, index) => ({
          id: uid("option"),
          key: String.fromCharCode(65 + index),
          html: a.content || "",
        }));
        const correctIndex = (q.answers || []).findIndex(a => a.isCorrect);
        return {
          id: uid("question"),
          number: q.number,
          type: mapServerQuestionType(q.type),
          points: 1,
          content: [],
          html: q.content || "",
          plain_text: "",
          options,
          answer: correctIndex >= 0 ? String.fromCharCode(65 + correctIndex) : "",
          solution_html: q.explain || "",
          rubric: [],
          needs_review: Boolean(q.needs_review),
        };
      });
    }

    const docxQuestionsInput = $("#import-docx-questions");
    const docxStatus = $("#docx-import-status");
    if (docxQuestionsInput) {
      docxQuestionsInput.addEventListener("change", async (event) => {
        const file = event.target.files[0];
        if (!file) return;
        const form = new FormData();
        form.append("file", file);
        event.target.disabled = true;
        docxStatus.hidden = false;
        docxStatus.textContent = "Đang đọc file Word và tách câu hỏi…";
        try {
          const response = await fetch("/api/import/docx-questions", { method: "POST", body: form });
          const result = await response.json();
          if (!response.ok) throw new Error(result.detail || "Không thể nhập file Word");

          documentEditor.innerHTML = result.document_html || documentEditor.innerHTML;
          refreshAST();

          const questions = mapServerQuestions(result.questions || []);
          const needsReviewCount = questions.filter(q => q.needs_review).length;
          state.sections = [{
            id: uid("section"),
            title: "Nhập từ Word",
            order: 1,
            questions,
          }];
          state.selected_question_id = questions[0]?.id || null;
          renderTree();
          renderQuestions();
          setMode("questions");

          docxStatus.textContent = `Đã nhận diện ${questions.length} câu hỏi. Công thức toán được giữ nguyên (MathML), không phải ảnh.` +
            (needsReviewCount ? ` ${needsReviewCount} câu chưa tự xác định được đáp án đúng — vui lòng bấm ★ để chọn tay.` : "");
        } catch (error) {
          docxStatus.textContent = "";
          docxStatus.hidden = true;
          alert(error.message);
        } finally {
          event.target.disabled = false;
          event.target.value = "";
        }
      });
    }

    function findQuestion(questionId) {
      for (const section of state.sections) {
        const question = section.questions.find(q => q.id === questionId);
        if (question) return { section, question };
      }
      return null;
    }

    function renderTree() {
      treeList.innerHTML = "";
      state.sections.forEach(section => {
        const sectionEl = document.createElement("div");
        sectionEl.className = "tree-section";
        sectionEl.innerHTML = `<strong>${section.title}</strong>`;
        section.questions.forEach(question => {
          const btn = document.createElement("button");
          btn.className = "tree-question";
          if (question.id === state.selected_question_id) btn.classList.add("active");
          const reviewBadge = question.needs_review ? " ⚠" : "";
          btn.textContent = `Câu ${question.number || "?"} · ${labelType(question.type)}${reviewBadge}`;
          if (question.needs_review) btn.classList.add("needs-review");
          btn.addEventListener("click", () => {
            state.selected_question_id = question.id;
            renderQuestions();
            renderTree();
          });
          sectionEl.appendChild(btn);
        });
        treeList.appendChild(sectionEl);
      });
    }

    function labelType(type) {
      return ({
        multiple_choice: "Trắc nghiệm",
        true_false: "Đúng/Sai",
        fill_blank: "Điền từ",
        essay: "Tự luận",
      })[type] || type;
    }

    function renderQuestions() {
      questionList.innerHTML = "";
      const all = flattenQuestions(state.sections);
      const selected = all.find(q => q.id === state.selected_question_id) || all[0];
      if (!selected) {
        questionList.innerHTML = `<section class="panel"><p>Chưa có câu hỏi. Quay lại Document Mode và bấm “Tách câu hỏi”.</p></section>`;
        return;
      }
      state.selected_question_id = selected.id;

      const result = findQuestion(selected.id);
      if (!result) return;
      const { section, question } = result;

      const card = document.createElement("section");
      card.className = "panel question-card";
      card.innerHTML = `
        <h3>${section.title} — Câu ${question.number}</h3>
        <div class="question-grid">
          <div class="field">
            <label>Loại câu hỏi</label>
            <select class="q-type">
              <option value="multiple_choice">Trắc nghiệm</option>
              <option value="true_false">Đúng/Sai</option>
              <option value="fill_blank">Điền từ</option>
              <option value="essay">Tự luận</option>
            </select>
          </div>
          <div class="field">
            <label>Điểm</label>
            <input class="q-points" type="number" min="0" step="0.25" value="${question.points || 1}">
          </div>
        </div>
        <div class="field">
          <label>Nội dung câu hỏi</label>
          <div class="question-content-editor" contenteditable="true"></div>
          <button class="insert-question-math">∑ Chèn công thức trực quan</button>
        </div>
        <div class="options-box"></div>
        <div class="field">
          <label>Đáp án đúng</label>
          <input class="q-answer" value="${question.answer || ""}" placeholder="A, Đúng, nội dung cần điền...">
        </div>
        <div class="field">
          <label>Hướng dẫn giải</label>
          <div class="question-content-editor q-solution" contenteditable="true"></div>
        </div>
        <div class="row-actions">
          <button class="add-option">+ Phương án</button>
          <button class="delete-question danger">Xóa câu</button>
        </div>
      `;

      const typeSelect = $(".q-type", card);
      typeSelect.value = question.type;
      const contentEditor = $(".question-content-editor", card);
      contentEditor.innerHTML = question.html || "";
      const solutionEditor = $(".q-solution", card);
      solutionEditor.innerHTML = question.solution_html || "";

      function renderOptions() {
        const box = $(".options-box", card);
        if (!["multiple_choice", "true_false"].includes(question.type)) {
          box.innerHTML = "";
          return;
        }

        if (question.type === "true_false" && !question.options.length) {
          question.options = [
            { id: uid("option"), key: "Đ", html: "Đúng" },
            { id: uid("option"), key: "S", html: "Sai" },
          ];
        }

        box.innerHTML = `<label>Phương án <small>(bấm ★ để đánh dấu đáp án đúng)</small></label>`;
        question.options.forEach((option, index) => {
          const row = document.createElement("div");
          row.className = "option-row";
          const isCorrect = (option.key || String.fromCharCode(65 + index)) === (question.answer || "").trim().toUpperCase();
          row.innerHTML = `
            <span class="option-label">${option.key || String.fromCharCode(65 + index)}</span>
            <button class="mark-correct ${isCorrect ? "active" : ""}" title="Đánh dấu là đáp án đúng">★</button>
            <div class="option-content" contenteditable="true"></div>
            <button class="danger">×</button>
          `;
          const contentEl = $(".option-content", row);
          contentEl.innerHTML = option.html || "";
          contentEl.addEventListener("input", () => option.html = contentEl.innerHTML);
          $(".mark-correct", row).addEventListener("click", () => {
            question.answer = option.key || String.fromCharCode(65 + index);
            renderOptions();
          });
          $(".danger", row).addEventListener("click", () => {
            question.options.splice(index, 1);
            renderOptions();
          });
          box.appendChild(row);
        });
        typeset(box);
      }

      typeSelect.addEventListener("change", e => {
        question.type = e.target.value;
        renderOptions();
        renderTree();
      });
      $(".q-points", card).addEventListener("input", e => question.points = Number(e.target.value || 1));
      contentEditor.addEventListener("input", () => question.html = contentEditor.innerHTML);
      solutionEditor.addEventListener("input", () => question.solution_html = solutionEditor.innerHTML);
      $(".q-answer", card).addEventListener("input", e => question.answer = e.target.value);
      $(".insert-question-math", card).addEventListener("click", () => openMath(contentEditor));
      $(".add-option", card).addEventListener("click", () => {
        const key = String.fromCharCode(65 + question.options.length);
        question.options.push({ id: uid("option"), key, html: "" });
        renderOptions();
      });
      $(".delete-question", card).addEventListener("click", () => {
        if (!confirm("Xóa câu hỏi này?")) return;
        section.questions = section.questions.filter(q => q.id !== question.id);
        state.selected_question_id = flattenQuestions(state.sections)[0]?.id || null;
        renderTree();
        renderQuestions();
      });

      renderOptions();
      questionList.appendChild(card);
      typeset(contentEditor);
      typeset(solutionEditor);
    }

    $("#parse-document").addEventListener("click", () => {
      refreshAST();
      state.sections = parseASTToQuestions(state.ast);
      state.selected_question_id = flattenQuestions(state.sections)[0]?.id || null;
      renderTree();
      renderQuestions();
      setMode("questions");
    });

    $("#add-question").addEventListener("click", () => {
      if (!state.sections.length) {
        state.sections.push({ id: uid("section"), title: "Nội dung đề", order: 1, questions: [] });
      }
      const section = state.sections[state.sections.length - 1];
      const question = {
        id: uid("question"),
        number: section.questions.length + 1,
        type: "essay",
        points: 1,
        content: [],
        html: "<p>Câu hỏi mới</p>",
        plain_text: "Câu hỏi mới",
        options: [],
        answer: "",
        solution_html: "",
        rubric: [],
      };
      section.questions.push(question);
      state.selected_question_id = question.id;
      renderTree();
      renderQuestions();
    });

    async function saveExam(publish = false) {
      refreshAST();
      const questions = flattenQuestions(state.sections);
      const payload = {
        id: state.id,
        title: $("#exam-title").value.trim() || "Đề thi chưa đặt tên",
        description: state.description,
        duration_minutes: Number($("#exam-duration").value || 45),
        document_html: documentEditor.innerHTML,
        ast: state.ast,
        questions,
        published: publish || state.published,
        show_solutions: $("#show-solutions").checked,
      };

      $("#save-status").textContent = "Đang lưu…";
      const response = await fetch("/api/exams", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = await response.json();
      if (!response.ok) {
        $("#save-status").textContent = "Lưu thất bại";
        throw new Error(result.detail || "Không thể lưu");
      }
      state.id = result.id;
      state.published = payload.published;
      $("#save-status").textContent = publish ? "Đã phát hành" : "Đã lưu";
      if (!location.pathname.includes(`/editor/${state.id}`)) {
        history.replaceState(null, "", `/editor/${state.id}`);
      }
    }

    $("#save-exam").addEventListener("click", () => saveExam(false).catch(e => alert(e.message)));
    $("#publish-exam").addEventListener("click", () => saveExam(true).catch(e => alert(e.message)));

    refreshAST();
    renderTree();
    renderQuestions();
  }

  function setupStudentPage() {
    const dataNode = $("#student-questions");
    if (!dataNode) return;
    let questions = [];
    try { questions = JSON.parse(dataNode.textContent || "[]"); } catch {}
    const list = $("#student-question-list");
    const answers = {};

    questions.forEach((question, index) => {
      const card = document.createElement("section");
      card.className = "panel student-question";
      card.innerHTML = `<h3>Câu ${index + 1} <small>(${question.points || 1} điểm)</small></h3><div class="prompt">${question.html || ""}</div>`;

      if (question.type === "multiple_choice" || question.type === "true_false") {
        (question.options || []).forEach(option => {
          const label = document.createElement("label");
          label.className = "student-option";
          label.innerHTML = `<input type="radio" name="q_${question.id}" value="${option.key}"><strong>${option.key}.</strong><span>${option.html}</span>`;
          $("input", label).addEventListener("change", e => answers[String(question.id)] = e.target.value);
          card.appendChild(label);
        });
      } else if (question.type === "fill_blank") {
        const input = document.createElement("input");
        input.placeholder = "Nhập đáp án";
        input.addEventListener("input", e => answers[String(question.id)] = e.target.value);
        card.appendChild(input);
      } else {
        const toolbar = document.createElement("div");
        toolbar.className = "essay-toolbar";
        toolbar.innerHTML = `<button>∑ Công thức</button><button class="toggle-draw">✍ Viết tay</button>`;
        const editor = document.createElement("div");
        editor.className = "essay-editor";
        editor.contentEditable = "true";
        editor.addEventListener("input", () => {
          answers[String(question.id)] = {
            html: editor.innerHTML,
            drawing: answers[String(question.id)]?.drawing || "",
          };
        });

        const canvas = document.createElement("canvas");
        canvas.className = "drawing-canvas";
        canvas.width = 1000;
        canvas.height = 320;
        canvas.hidden = true;
        initCanvas(canvas, dataUrl => {
          answers[String(question.id)] = {
            html: editor.innerHTML,
            drawing: dataUrl,
          };
        });

        $("button", toolbar).addEventListener("click", () => {
          const latex = prompt("Nhập nhanh công thức hoặc dùng bàn phím toán của thiết bị:");
          if (!latex) return;
          editor.focus();
          document.execCommand("insertHTML", false, `<math-field read-only value="${latex.replace(/"/g, "&quot;")}"></math-field>&nbsp;`);
          answers[String(question.id)] = { html: editor.innerHTML, drawing: "" };
        });

        $(".toggle-draw", toolbar).addEventListener("click", () => canvas.hidden = !canvas.hidden);

        card.append(toolbar, editor, canvas);
      }
      list.appendChild(card);
      typeset(card);
    });

    $("#submit-exam").addEventListener("click", async () => {
      const studentName = $("#student-name").value.trim();
      if (!studentName) {
        alert("Vui lòng nhập họ tên học sinh.");
        return;
      }

      const response = await fetch(`/api/exams/${window.EXAM_ID}/submit`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ student_name: studentName, answers }),
      });
      const result = await response.json();
      if (!response.ok) {
        alert(result.detail || "Không thể nộp bài");
        return;
      }

      $("#submit-result").innerHTML = `
        <div class="result-box">
          <strong>Đã nộp bài.</strong>
          <p>Điểm tự động: ${result.score}/${result.max_score}</p>
          <p>Câu tự luận đang chờ giáo viên chấm.</p>
        </div>
      `;
      window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
    });
  }

  function initCanvas(canvas, onChange) {
    const ctx = canvas.getContext("2d");
    ctx.lineWidth = 3;
    ctx.lineCap = "round";
    let drawing = false;

    const point = event => {
      const rect = canvas.getBoundingClientRect();
      const touch = event.touches?.[0];
      const clientX = touch?.clientX ?? event.clientX;
      const clientY = touch?.clientY ?? event.clientY;
      return {
        x: (clientX - rect.left) * (canvas.width / rect.width),
        y: (clientY - rect.top) * (canvas.height / rect.height),
      };
    };

    const start = event => {
      event.preventDefault();
      drawing = true;
      const p = point(event);
      ctx.beginPath();
      ctx.moveTo(p.x, p.y);
    };
    const move = event => {
      if (!drawing) return;
      event.preventDefault();
      const p = point(event);
      ctx.lineTo(p.x, p.y);
      ctx.stroke();
    };
    const end = () => {
      if (!drawing) return;
      drawing = false;
      onChange(canvas.toDataURL("image/png"));
    };

    canvas.addEventListener("pointerdown", start);
    canvas.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
  }

  document.addEventListener("DOMContentLoaded", () => {
    setupEditorPage();
    setupStudentPage();
  });
})();
