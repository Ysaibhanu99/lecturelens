const $ = selector => document.querySelector(selector);
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const megabytes = bytes => (bytes / 1048576).toLocaleString(undefined, {maximumFractionDigits: 2}) + " MB";
function setProgress(bar, fraction) {
  bar.hidden = fraction == null;
  if (fraction != null) bar.value = Math.round(100 * Math.min(1, Math.max(0, fraction)));
}
const question = $("#question");
const viewer = $("#viewer");
const player = $("#viewer video");
const preview = $("#frame video");
const drawer = $("#drawer");
const picker = $("#picker");
let current = null;
let searching = false;
let uploading = false;
let rebuilding = false;
let setupTimer = null;
let readyBannerShown = false;

async function api(url, body, method = "POST") {
  const options = {};
  if (body instanceof FormData) {
    Object.assign(options, {method: "POST", headers: {"X-LectureLens": "upload"}, body});
  } else if (body) {
    Object.assign(options, {method, headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body)});
  }
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The local server could not complete the request.");
  return data;
}

function openDialog(dialog) {
  const opener = document.activeElement;
  dialog.addEventListener("close", () => {
    const visible = opener && opener.isConnected && !opener.closest("[hidden]") && opener.getClientRects().length;
    (visible ? opener : $("#home")).focus?.();
  }, {once: true});
  dialog.showModal();
}

function status(message = "", error = false) {
  $("#status").textContent = message;
  $("#status").classList.toggle("error", error);
  $("#ai-settings").hidden = !/(GEMINI_API_KEY|Gemini key)/i.test(message);
}

function reset(title, meta = "") {
  $("#title").textContent = title;
  $("#meta").textContent = meta;
  status();
  $("#results").hidden = $("#library").hidden = true;
  $("#cloud").checked = false;
  preview.onerror = null;
  preview.removeAttribute("src");
  preview.load();
  $(".scroll").scrollTop = 0;
}

function updateSearch() {
  const length = Array.from(question.value).length;
  $("#count").textContent = length + " / 500";
  $("#count").classList.toggle("error", length > 500);
  question.setCustomValidity(length > 500 ? "Use at most 500 characters." :
    length && !question.value.trim() ? "Enter a question." : "");
  $(".send").disabled = searching || question.disabled || !length || !question.validity.valid;
}

function navItem(list, label, action) {
  const item = document.createElement("li");
  const button = document.createElement("button");
  button.textContent = label;
  button.onclick = () => {
    drawer.close();
    action();
  };
  item.append(button);
  list.append(item);
  return button;
}

function historyList(questions) {
  $("#history").replaceChildren();
  for (const text of questions) {
    navItem($("#history"), text, () => {
      question.value = text;
      updateSearch();
      question.focus();
    });
  }
  $("#history").previousElementSibling.hidden = !questions.length;
}

function addCourse({course_id, name}) {
  picker.add(new Option(name, course_id));
  const button = navItem($("#courses"), name, () => selectCourse(course_id));
  button.dataset.id = course_id;
}

function taskMessage(root, message, failed = false) {
  const target = $("#" + root + "-message");
  if (target.textContent !== message) target.textContent = message;
  target.classList.toggle("error", failed);
}

function finishTask(root) {
  $("#" + root + "-stages").hidden = true;
  setProgress($("#" + root + "-stage"), null);
  $("#" + root + "-overall-row").hidden = true;
}

function renderTask(root, job) {
  taskMessage(root, job.stage || "");
  const list = $("#" + root + "-stages");
  list.replaceChildren();
  for (const step of job.steps || []) {
    const item = document.createElement("li");
    item.className = step.status;
    const measured = step.status === "active" && step.total;
    item.textContent = step.label + " · " + (step.status === "done" ? "Done" :
      step.status === "active" ? "In progress" + (measured ? " " + Math.round(100 * step.completed / step.total) + "%" : "") : "Waiting");
    list.append(item);
  }
  list.hidden = !list.children.length;
  setProgress($("#" + root + "-stage"), job.completed != null && job.total ? job.completed / job.total : null);
  $("#" + root + "-overall-row").hidden = !job.steps?.length;
  setProgress($("#" + root + "-overall"), job.steps?.length ? job.overall : null);
}

function ownsTask(id) {
  return $("#task").dataset.course === String(id);
}

function showTask(id) {
  const panel = $("#task");
  panel.hidden = false;
  panel.dataset.course = String(id);
}

function calibrationHelp(value) {
  return {
    "Automatic": "Full search is ready. LectureLens calibrated this course automatically.",
    "Labelled": "Full search is ready. This course uses a labelled calibration.",
    "Preview only": "Preview mode: passages show without a found or not-found decision. Repair search to run full search.",
    "Rebuild needed": "The saved index is missing or out of date. Repair search to rebuild it.",
    "No material": "Add material to index and calibrate this course.",
    "Reranker unavailable": "The reranker files are missing. Retry setup in Search and Processing, then repair search."
  }[value] || "";
}

function renderStorage() {
  const storage = current?.storage;
  const value = key => storage ? megabytes(storage[key]) : "—";
  $("#storage-video").textContent = value("video_bytes");
  $("#storage-pdf").textContent = value("pdf_bytes");
  $("#storage-transcript").textContent = value("transcript_bytes");
  $("#storage-index").textContent = value("index_bytes");
  const unused = storage?.unused_files || 0;
  $("#storage-unused").textContent = storage ?
    (unused ? megabytes(storage.unused_bytes) + " (" + plural(unused, "file") + ")" : "None") : "—";
  $("#cleanup").hidden = $("#cleanup").disabled = !unused;
}

async function selectCourse(id) {
  const course = current = {id, sources: [], questions: [], storage: null};
  $("#manage").hidden = !id;
  if (id) localStorage.setItem("lastCourse", id);
  else localStorage.removeItem("lastCourse");
  picker.value = String(id);
  picker.disabled = !id;
  course.name = picker.selectedOptions[0]?.text || "My courses";
  $("#home").textContent = course.name;
  $("#summary").textContent = "";
  $("#task").hidden = !ownsTask(id);
  $("#recovery").textContent = "";
  for (const button of document.querySelectorAll("#courses button")) {
    const active = Number(button.dataset.id) === id;
    button.classList.toggle("current", active);
    button.setAttribute("aria-current", String(active));
  }
  for (const button of document.querySelectorAll(".add")) button.disabled = !id;
  question.value = "";
  question.disabled = true;
  updateSearch();
  historyList([]);
  if (!id) {
    readiness().catch(() => {});
    return showLibrary();
  }
  reset("Loading course…");
  try {
    const [materials, recent] = await Promise.all([
      api("/api/courses/" + id + "/sources"), api("/api/courses/" + id + "/history")
    ]);
    if (current !== course) return;
    course.sources = materials.sources;
    course.storage = materials.storage;
    course.questions = recent.questions;
    historyList(course.questions);
    const videos = course.sources.filter(s => s.type === "video");
    const pdfs = course.sources.length - videos.length;
    const seconds = videos.reduce((sum, s) => sum + (s.duration_sec || 0), 0);
    $("#summary").textContent = [
      videos.length && plural(videos.length, "lecture"), pdfs && plural(pdfs, "PDF"),
      seconds && Math.max(1, Math.floor(seconds / 60)) + " min",
      course.sources.length && megabytes(materials.storage_bytes)
    ].filter(Boolean).join(" · ");
    question.disabled = !course.sources.some(s => s.status === "ready");
    updateSearch();
    renderStorage();
    showLibrary();
    readiness(id).catch(() => {});
  } catch (error) {
    if (current === course) {
      reset("Course unavailable");
      status(error.message, true);
    }
  }
}

function plural(count, noun) {
  return count + " " + noun + (count === 1 ? "" : "s");
}

function time(seconds) {
  const hours = Math.floor(seconds / 3600);
  const two = value => String(Math.floor(value) % 60).padStart(2, "0");
  return (hours ? hours + ":" : "") + two(seconds / 60) + ":" + two(seconds);
}

function locationText(hit) {
  return hit.page_no ? "Page " + hit.page_no : time(hit.start_sec) + " – " + time(hit.end_sec);
}

function sourceStatus(source) {
  if (source.status === "processing") return "Processing · " + Math.round(source.progress * 100) + "%";
  if (source.status === "failed") {
    return (source.error_message || "Import failed.") + " Retry the import, or remove the file and add it again.";
  }
  if (source.status !== "ready") return "Waiting to import";
  const detail = source.duration_sec ? "Video · " + time(source.duration_sec) :
    source.page_count ? "PDF · " + plural(source.page_count, "page") : "PDF";
  return source.size_bytes ? detail + " · " + megabytes(source.size_bytes) : detail;
}

function removeButton(source) {
  const button = document.createElement("button");
  button.className = "remove-source";
  button.textContent = "Remove";
  button.setAttribute("aria-label", "Remove " + source.file_name);
  button.onclick = () => confirmRemoval(source);
  return button;
}

function retryButton(source) {
  const button = document.createElement("button");
  button.textContent = "Retry";
  button.setAttribute("aria-label", "Retry import of " + source.file_name);
  button.onclick = () => retryImport(source);
  return button;
}

async function retryImport(source) {
  const course = current;
  showTask(course.id);
  taskMessage("task", "Retrying " + source.file_name + "…");
  finishTask("task");
  try {
    const job = await api("/api/courses/" + course.id + "/sources/" + source.source_id + "/retry", {});
    const result = await waitForImport(job, job => {
      if (job.stage && ownsTask(course.id)) renderTask("task", job);
    });
    if (!ownsTask(course.id)) return;
    taskMessage("task", result.duplicate ?
      "“" + source.file_name + "” is already in this course." :
      result.calibrated ? "Course ready. Ask a question below." :
        "File saved. Course ready for search preview. Open Settings → Storage → Repair search index and calibration to run full search.");
    finishTask("task");
  } catch (error) {
    if (!ownsTask(course.id)) return;
    taskMessage("task", error.message, true);
    finishTask("task");
  } finally {
    if (current?.id === course.id) await selectCourse(course.id);
  }
}

function showLibrary() {
  reset(current.id ? "Course materials" : "Welcome to LectureLens");
  $("#library").hidden = false;
  $("#welcome").hidden = $("#welcome-settings").hidden = !!current.id;
  $("#empty").hidden = !current.id || current.sources.length > 0;
  $("#materials").replaceChildren();
  $("#start").hidden = current.sources.length > 0;
  if (!current.sources.length) {
    if (!current.id) status("Create a course to start searching.");
    $("#start").textContent = current.id ? "Add material" : "Create a course";
    return;
  }
  if (!current.sources.some(s => s.status === "ready")) {
    status("No material is ready yet. Retry the failed import or add another file.");
  }
  const featured = current.sources.find(s => s.duration_sec && s.status === "ready");
  if (featured) {
    const cover = $("#cover").content.firstElementChild.cloneNode(true);
    cover.querySelector("h2").textContent = featured.file_name;
    cover.querySelector("small").textContent = sourceStatus(featured);
    const frame = cover.querySelector(".frame");
    frame.setAttribute("aria-label", "Play " + featured.file_name);
    const still = cover.querySelector("video");
    still.onerror = () => { frame.hidden = true; };
    still.src = "/api/media/" + featured.source_id + "#t=" + featured.duration_sec / 10;
    frame.onclick = cover.querySelector(".watch").onclick = () => openMedia(featured);
    cover.querySelector("small").append(removeButton(featured));
    $("#materials").append(cover);
  }
  for (const source of current.sources) {
    if (source === featured) continue;
    const row = document.createElement("li");
    row.className = "split";
    const text = document.createElement("div");
    text.textContent = source.file_name;
    const detail = document.createElement("small");
    detail.textContent = sourceStatus(source);
    text.append(detail);
    const actions = document.createElement("div");
    actions.className = "row";
    row.append(text, actions);
    if (source.status === "ready") {
      const open = document.createElement("button");
      open.textContent = source.type === "pdf" ? "Open PDF" : "Play lecture";
      open.onclick = () => openMedia(source);
      actions.append(open);
    }
    if (source.status === "failed") actions.append(retryButton(source));
    actions.append(removeButton(source));
    $("#materials").append(row);
  }
}

function openMedia(item, hits = []) {
  const url = "/api/media/" + item.source_id;
  const pdf = (item.source_type || item.type) === "pdf";
  const link = $("#viewer a");
  $("#viewer-title").textContent = item.file_name + (!pdf && item.snippet ? " · " + locationText(item) : "");
  $("#transcript").textContent = item.snippet || "";
  $("#transcript").scrollTop = 0;
  $("#viewer [role=alert]").textContent = "";
  $("#pdf").hidden = link.hidden = !pdf;
  player.pause();
  player.hidden = pdf;
  if (!viewer.open) openDialog(viewer);
  const position = hits.indexOf(item);
  $("#matches").hidden = hits.length < 2;
  $("#matches span").textContent = "Match " + (position + 1) + " of " + hits.length;
  $("#match-prev").disabled = position <= 0;
  $("#match-next").disabled = position >= hits.length - 1;
  $("#match-prev").onclick = () => openMedia(hits[position - 1], hits);
  $("#match-next").onclick = () => openMedia(hits[position + 1], hits);
  if (pdf) {
    const total = current.sources.find(s => s.source_id === item.source_id)?.page_count || item.page_no || 1;
    const image = $("#sheet img");
    let page = item.page_no || 1;
    let zoom = 100;
    function resize(value) {
      zoom = value;
      image.style.width = zoom + "%";
      $("#fit").textContent = zoom + "%";
      $("#zoom-in").disabled = zoom >= 300;
      $("#zoom-out").disabled = zoom <= 50;
    }
    function navigate(number) {
      page = number;
      link.href = url + "#page=" + page;
      $("#viewer [role=alert]").textContent = "";
      $("#page-label").textContent = "Page " + page + " of " + total;
      $("#page-prev").disabled = page === 1;
      $("#page-next").disabled = page >= total;
      $("#sheet").scrollTo(0, 0);
      image.alt = item.file_name + ", page " + page;
      image.src = url + "/pages/" + page;
      $("#transcript").textContent = page === item.page_no ? item.snippet : "";
    }
    image.onerror = () => { $("#viewer [role=alert]").textContent = "Page unavailable. Open the original PDF."; };
    $("#page-prev").onclick = () => navigate(page - 1);
    $("#page-next").onclick = () => navigate(page + 1);
    $("#zoom-in").onclick = () => resize(zoom + 25);
    $("#zoom-out").onclick = () => resize(zoom - 25);
    $("#fit").onclick = () => resize(100);
    resize(100);
    navigate(page);
  } else {
    player.src = url;
    player.currentTime = Math.max(0, (item.start_sec || 0) - 2);
    player.play().catch(error => {
      if (viewer.open && error.name !== "AbortError") {
        $("#viewer [role=alert]").textContent = "Playback could not start. Check the video or use the player controls.";
      }
    });
  }
}

viewer.onclose = () => {
  player.pause();
  player.removeAttribute("src");
  player.load();
  $("#sheet img").onerror = null;
  $("#sheet img").removeAttribute("src");
};

// Show a short verbatim extract here. The viewer keeps the entire stored passage.
function excerpt(hit, hits) {
  const text = hit.snippet;
  const title = $("#title").textContent;
  if (hit.source_type === "pdf" && /\d/.test(title)) {
    // Flattened tables can repeat a number and group code on nonadjacent pages.
    const terms = title.toLowerCase().match(/[a-z0-9]+/g) || [];
    const rows = [...text.matchAll(/\b(\d+) ([a-z]+\d+)\b(?: \S+){1,4}/gi)].filter(([, number, code]) =>
      terms.includes(code.toLowerCase()) || (terms.includes(number) && hits.some(other =>
        other.source_id === hit.source_id && other.page_no !== hit.page_no &&
        (" " + other.snippet + " ").includes(" " + number + " " + code + " "))));
    if (rows.length) return rows.slice(0, 5).map(row => row[0]).join(" … ") + " …";
  }
  if (text.length <= 200) return text;
  const terms = title.replace(/([a-z])([A-Z])/g, "$1 $2")
    .toLowerCase().match(/[a-z0-9]{3,}/g) || [];
  const sentences = new Intl.Segmenter("en", {granularity: "sentence"}).segment(text);
  let best = 0;
  let start = 0;
  for (const {segment, index} of sentences) {
    const words = segment.toLowerCase().match(/[a-z0-9]+/g) || [];
    const score = terms.filter(term => words.includes(term)).length;
    if (score > best) {
      best = score;
      start = index;
    }
  }
  const passage = text.slice(start);
  const stop = passage.slice(70, 200).search(/[.!?](?=\s|$)/);
  if (stop >= 0) return passage.slice(0, stop + 71);
  if (passage.length <= 200) return passage;
  const end = passage.lastIndexOf(" ", 196);
  return passage.slice(0, end > 100 ? end : 196) + "…";
}

function displayResults(hits, claims) {
  const answer = $("#claims");
  answer.replaceChildren();
  $("#answer").hidden = !claims;
  if (claims) {
    const sources = new Set();
    for (const claim of claims) {
      const paragraph = document.createElement("p");
      paragraph.textContent = claim.text;
      for (const label of claim.citations) {
        const hit = hits.find(item => "[C" + item.chunk_id + "]" === label);
        const link = document.createElement("button");
        link.textContent = "[" + hit.rank + "]";
        link.title = hit.file_name + " · " + locationText(hit);
        link.setAttribute("aria-label", "Open source " + hit.rank + ", " + link.title);
        link.onclick = () => openMedia(hit, hits);
        paragraph.append(" ", link);
        sources.add(link.textContent + " " + link.title);
      }
      answer.append(paragraph);
    }
    const copy = $("#copy-answer");
    copy.textContent = "Copy answer";
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(answer.innerText + "\n\n" + [...sources].join("\n"));
        copy.textContent = "Copied";
      } catch {
        copy.textContent = "Copy failed. Select text manually.";
      }
    };
  }
  const first = hits[0];
  const sameSource = hits.filter(hit => hit.source_id === first.source_id);
  const sources = new Set(hits.map(hit => hit.source_id)).size;
  const pdf = first.source_type === "pdf";
  $("#meta").textContent = plural(hits.length, "passage") + " in " +
    (sources === 1 ? (pdf ? "1 PDF" : "1 lecture") : plural(sources, "source"));
  $("#results").hidden = false;
  $("#filename").textContent = first.file_name;
  $("#location").textContent = locationText(first);
  $("#excerpt").textContent = "“" + excerpt(first, hits) + "”";
  $("#watch span").textContent = pdf ? "Open page" : "Play passage";
  $("#watch").classList.toggle("play", !pdf);
  $("#watch svg").toggleAttribute("hidden", pdf);
  $("#watch").onclick = $("#frame").onclick = () => openMedia(first, hits);
  $("#frame").setAttribute("aria-label", "Open " + first.file_name + " · " + locationText(first));
  preview.hidden = pdf;
  $("#fallback").hidden = !pdf;
  $("#fallback").textContent = pdf ? "PDF · " + locationText(first) : "Open video";
  const duration = current.sources.find(s => s.source_id === first.source_id)?.duration_sec;
  $(".timeline").hidden = pdf || !duration;
  $(".track").replaceChildren();
  if (!pdf) {
    preview.onerror = () => {
      preview.hidden = true;
      $("#fallback").hidden = false;
    };
    preview.src = "/api/media/" + first.source_id + "#t=" + (first.start_sec + first.end_sec) / 2;
    if (duration) {
      $("#duration").textContent = time(duration);
      for (const hit of sameSource) {
        const mark = document.createElement("button");
        mark.style.left = (100 * hit.start_sec / duration) + "%";
        mark.classList.toggle("current", hit === first);
        mark.title = "Play at " + time(hit.start_sec);
        mark.setAttribute("aria-label", mark.title);
        mark.onclick = () => openMedia(hit, hits);
        $(".track").append(mark);
      }
    }
  }
  $("#other-title").hidden = hits.length === 1;
  $("#other-title").textContent = sources !== 1 ? "Other passages" :
    (pdf ? "Elsewhere in this PDF" : "Elsewhere in this lecture");
  $("#other").replaceChildren();
  for (const hit of hits.slice(1)) {
    const button = $("#passage").content.firstElementChild.cloneNode(true);
    button.querySelector(".row span").textContent = locationText(hit);
    button.querySelector("svg").toggleAttribute("hidden", hit.source_type === "pdf");
    button.classList.toggle("play", hit.source_type === "video");
    button.querySelector(".quote").textContent = (sources > 1 ? hit.file_name + " · " : "") + excerpt(hit, hits);
    button.onclick = () => openMedia(hit, hits);
    $("#other").append(button);
  }
}

question.oninput = updateSearch;
question.onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    $("#search").requestSubmit();
  }
};
$("#search").onsubmit = async event => {
  event.preventDefault();
  if ($(".send").disabled) return;
  const course = current;
  const text = question.value.trim();
  const useCloud = $("#cloud").checked;
  searching = true;
  updateSearch();
  reset(text);
  status("Searching your course…");
  try {
    let result = await api("/api/search", {course_id: course.id, question: text,
      allow_preview: true, use_cloud: useCloud});
    while (result.job_id) {
      if (course === current && result.stage && result.stage !== $("#status").textContent) status(result.stage);
      await pause(250);
      result = await api("/api/search/" + result.job_id);
    }
    if (course !== current) return;
    const isPreview = result.outcome === "preview";
    status(isPreview ? "Search preview · Calibration is incomplete. Check the suggested passages." :
      result.message);
    if (result.results.length) displayResults(result.results, result.answer);
    if (!isPreview) {
      course.questions = [text, ...course.questions.filter(q => q !== text)].slice(0, 8);
      historyList(course.questions);
      if (course === current) readiness(course.id).catch(() => {});
    }
    if (question.value.trim() === text) question.value = "";
  } catch (error) {
    if (course === current) status(error.message, true);
  } finally {
    searching = false;
    updateSearch();
  }
};

$("#new").onclick = () => {
  drawer.close();
  $("#create-form").reset();
  $("#create [role=alert]").textContent = "";
  openDialog($("#create"));
};
$("#create-form").onsubmit = async event => {
  event.preventDefault();
  const submit = $("#create-form button");
  if (submit.disabled) return;
  submit.disabled = true;
  try {
    const course = await api("/api/courses", {name: $("#name").value});
    addCourse(course);
    $("#create").close();
    await selectCourse(course.course_id);
  } catch (error) {
    $("#create [role=alert]").textContent = error.message;
  } finally {
    submit.disabled = false;
  }
};

$("#manage").onclick = () => {
  $("#rename").value = current.name;
  $("#manage-course [role=alert]").textContent = "";
  openDialog($("#manage-course"));
};
$("#rename-form").onsubmit = async event => {
  event.preventDefault();
  const id = current.id;
  try {
    const {name} = await api("/api/courses/" + id, {name: $("#rename").value}, "PATCH");
    picker.querySelector('option[value="' + id + '"]').text = name;
    $('#courses button[data-id="' + id + '"]').textContent = name;
    if (current.id === id) {
      current.name = name;
      $("#home").textContent = name;
    }
    $("#manage-course").close();
  } catch (error) {
    $("#manage-course [role=alert]").textContent = error.message;
  }
};

async function waitForImport(job, update) {
  while (job.job_id) {
    update(job);
    await pause(500);
    job = await api("/api/imports/" + job.job_id);
  }
  return job;
}

function confirmAction(title, text, label, action) {
  const submit = $("#remove");
  $("#confirm-title").textContent = title;
  $("#consequence").textContent = text;
  $("#confirm [role=alert]").textContent = "";
  submit.textContent = label;
  submit.onclick = async () => {
    if (submit.disabled) return;
    submit.disabled = true;
    $("#confirm [role=alert]").textContent = "";
    try {
      await action();
    } catch (error) {
      $("#confirm [role=alert]").textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  };
  openDialog($("#confirm"));
}

function confirmRemoval(source) {
  const course = current;
  $("#manage-course").close();
  const text = (source ?
    "Remove “" + source.file_name + "” from " + course.name + " and rebuild search?" :
    "Delete “" + course.name + "”, including its materials, index and search history?") +
    " Original files outside LectureLens will stay on this computer. This cannot be undone.";
  confirmAction(source ? "Remove material?" : "Delete course?", text,
    source ? "Remove material" : "Delete course", async () => {
      if (course !== current) return;
      const url = "/api/courses/" + course.id + (source ? "/sources/" + source.source_id : "");
      const job = await api(url, {confirmed: true}, "DELETE");
      $("#confirm").close();
      if (!source) {
        location.reload();
        return;
      }
      if (current?.id !== course.id) return;
      await selectCourse(course.id);
      if (current?.id !== course.id) return;
      $("#search-warning").hidden = true;
      showTask(course.id);
      taskMessage("task", "Material removed. Updating search…");
      finishTask("task");
      status();
      try {
        const result = await waitForImport(job, job => {
          if (job.stage && ownsTask(course.id)) renderTask("task", job);
        });
        if (!ownsTask(course.id)) return;
        taskMessage("task", result.empty ? "Material removed." : result.calibrated ?
          "Course ready. Ask a question below." :
          "Search preview is available. Open Settings → Storage to repair search.");
        finishTask("task");
        if (current?.id === course.id) readiness(course.id).catch(() => {});
      } catch (error) {
        if (ownsTask(course.id)) {
          taskMessage("task", error.message, true);
          finishTask("task");
        }
      }
    });
}

function confirmCleanup() {
  if (!current?.id) return;
  const id = current.id;
  confirmAction("Remove unused files?",
    "Remove temporary files and retired folders from " + current.name +
    " storage? Originals, the search index and incomplete downloads kept for resume stay on this computer.",
    "Remove files", async () => {
      await api("/api/courses/" + id + "/cleanup", {confirmed: true});
      $("#confirm").close();
      if (current?.id === id) {
        await selectCourse(id);
        renderSetup(await api("/api/setup"));
      }
    });
}

$("#keep").onclick = () => $("#confirm").close();
$("#delete-course").onclick = () => confirmRemoval();
$("#cleanup").onclick = confirmCleanup;

function showUpload() {
  if (!uploading) {
    $("#upload-form").reset();
    taskMessage("upload", "");
    finishTask("upload");
    $("#destination").textContent = current.name;
  }
  openDialog($("#upload"));
}

$("#upload-form").onsubmit = async event => {
  event.preventDefault();
  if (uploading) return;
  const course = current;
  const file = $("#file").files[0];
  const body = new FormData();
  body.append("file", file);
  const url = "/api/courses/" + course.id + "/sources";
  const copying = "Copying " + file.name + "…";
  uploading = true;
  $("#upload-form button").disabled = $("#file").disabled = true;
  taskMessage("upload", copying);
  finishTask("upload");
  showTask(course.id);
  taskMessage("task", copying);
  finishTask("task");
  if (course === current) {
    $("#empty").hidden = true;
    $("#connection").textContent = "Preparing material…";
  }
  try {
    const job = await waitForImport(await api(url, body), job => {
      if (!job.stage) return;
      renderTask("upload", job);
      if (ownsTask(course.id)) renderTask("task", job);
    });
    const final = job.duplicate ?
      "“" + file.name + "” is already in this course. No new copy was added." +
        (job.calibrated ? " Search is ready." : " Search preview is available.") :
      job.calibrated ? "Course ready. Ask a question below." :
        "File saved. Course ready for search preview. Open Settings → Storage → Repair search index and calibration to run full search.";
    taskMessage("upload", final);
    finishTask("upload");
    if (ownsTask(course.id)) {
      taskMessage("task", final);
      finishTask("task");
    }
    $("#upload-form").reset();
  } catch (error) {
    taskMessage("upload", error.message, true);
    finishTask("upload");
    if (ownsTask(course.id)) {
      taskMessage("task", error.message, true);
      finishTask("task");
    }
  } finally {
    uploading = false;
    $("#upload-form button").disabled = $("#file").disabled = false;
    if (current.id === course.id) await selectCourse(course.id);
  }
};

$("#theme").value = document.documentElement.dataset.theme;
$("#theme").onchange = event => {
  document.documentElement.dataset.theme = event.target.value;
  localStorage.setItem("theme", event.target.value);
};

let statusRequest = 0;
async function readiness(id) {
  const request = ++statusRequest;
  const info = await api("/api/status" + (id ? "?course_id=" + id : ""));
  if (request !== statusRequest || (current?.id || null) !== (id || null)) return;
  const ready = ["Automatic", "Labelled"].includes(info.calibration);
  $("#connection").textContent = !info.available ? "Set up models" : !id ? "On this device" :
    !info.passages ? "No material yet" : ready ? "Full search ready" : "Preview only";
  $("#local_models").textContent = info.embedding_status;
  if (!id || current?.id !== id) {
    if (!id) {
      $("#search-warning").hidden = true;
      $("#repair-quick").disabled = true;
    }
    return;
  }
  $("#indexed").textContent = info.indexed + " of " + info.passages;
  $("#calibration").textContent = info.calibration;
  $("#calibration-help").textContent = calibrationHelp(info.calibration);
  $("#storage").textContent = megabytes(info.storage_bytes);
  $("#storage-models").textContent = megabytes(info.models_bytes);
  $("#storage-free").textContent = megabytes(info.free_bytes);
  const needsRepair = info.passages > 0 && !ready;
  $("#search-warning").hidden = !needsRepair;
  if (needsRepair) {
    $("#search-warning-text").textContent = {
      "Rebuild needed": "The search index is missing or out of date. Repair search to rebuild it.",
      "Reranker unavailable": "The reranker files are unavailable. Retry setup, then repair search."
    }[info.calibration] || "Search preview only. Repair search to run full search.";
  }
  $("#repair-quick").disabled = $("#rebuild").disabled = !info.available || !info.passages || rebuilding;
}

function showSetup(message, failed = false) {
  $("#model-progress").hidden = !message;
  $("#model-progress span").textContent = message;
  $("#setup-status").textContent = message;
  $("#retry-setup").hidden = !failed;
  if (failed) $("#setup-models").disabled = false;
}

function renderSetup(state) {
  for (const [name, id] of [["BGE-M3", "model-bge"], ["MiniLM", "model-minilm"], ["Whisper Base", "model-whisper"]]) {
    const item = (state.components || []).find(component => component.name === name);
    $("#" + id).textContent = !item ? "Unknown" : item.ready ? "Ready" :
      megabytes(item.downloaded_bytes) + " of " + megabytes(item.total_bytes) + " downloaded · " +
      megabytes(Math.max(0, item.total_bytes - item.downloaded_bytes)) + " remaining";
  }
  const remaining = Math.max(0, (state.total_bytes || 0) - (state.downloaded_bytes || 0));
  $("#setup-summary").textContent = state.total_bytes ?
    megabytes(state.downloaded_bytes) + " downloaded of " + megabytes(state.total_bytes) + " · " +
    megabytes(remaining) + " remaining · " + megabytes(state.free_bytes) + " free" : "";
  const fraction = state.status === "running" && state.total_bytes ?
    state.downloaded_bytes / state.total_bytes : null;
  setProgress($("#setup-progress"), fraction);
  setProgress($("#banner-progress"), fraction);
  const lowSpace = state.enough_space === false;
  $("#open-storage-warning").hidden = !lowSpace;
  const parts = state.partial_files || [];
  $("#model-partials").hidden = !parts.length;
  $("#model-partials").textContent = parts.length ?
    "Incomplete downloads kept for resume: " + parts.map(part => part.name + " (" + megabytes(part.bytes) + ")").join(", ") + "." : "";
  $("#setup-models").textContent = {ready: "Check local models",
    failed: parts.length ? "Resume download" : "Retry setup", running: "Downloading…"}[state.status] ||
    (parts.length ? "Resume download" : "Download local models");
  $("#setup-models").disabled = state.status === "running";
  $("#retry-setup").hidden = state.status !== "failed";
  $("#retry-setup").textContent = parts.length ? "Resume setup" : "Retry setup";
}

async function checkSetup() {
  clearTimeout(setupTimer);
  const state = await api("/api/setup");
  const running = state.status === "running";
  if (state.status === "ready" && !readyBannerShown) {
    readyBannerShown = true;
    showSetup("Local search is ready. Gemini answers are optional.");
  } else {
    showSetup(state.status === "ready" ? "" : state.stage, state.status === "failed");
  }
  renderSetup(state);
  const lowSpace = state.enough_space === false;
  $("#setup-status").textContent = lowSpace ?
    "Not enough disk space for local models. Open Storage to check disk space." :
    state.status === "ready" ? "Local models ready." : state.stage;
  $("#continue-workspace").hidden = state.status !== "ready";
  $("#banner-storage").hidden = !lowSpace;
  if (running) {
    setupTimer = setTimeout(() => checkSetup().catch(error => {
      showSetup(error.message, true);
    }), 500);
  } else if (state.status === "ready" || state.status === "failed") {
    await readiness(current?.id);
  }
  return state;
}

async function startSetup(automatic = false) {
  showSetup("Checking local models…");
  $("#setup-models").disabled = true;
  try {
    await api("/api/setup", {automatic});
    await checkSetup();
  } catch (error) {
    showSetup(error.message, true);
  }
}
$("#retry-setup").onclick = $("#setup-models").onclick = () => startSetup();
$("#continue-workspace").onclick = () => {
  $("#model-progress").hidden = true;
  $("#continue-workspace").hidden = true;
};

async function repairSearch() {
  if (rebuilding || !current?.id) return;
  const id = current.id;
  const message = $("#recovery");
  rebuilding = true;
  $("#rebuild").disabled = $("#repair-quick").disabled = true;
  $("#search-warning").hidden = true;
  showTask(id);
  message.textContent = "Preparing search…";
  taskMessage("task", "Preparing search…");
  finishTask("task");
  try {
    const job = await api("/api/courses/" + id + "/rebuild", {});
    const result = await waitForImport(job, job => {
      if (!job.stage || !ownsTask(id)) return;
      if (current?.id === id) message.textContent = job.stage;
      renderTask("task", job);
    });
    if (!ownsTask(id)) return;
    const final = result.calibrated ? "Search is ready." :
      "Search preview only. Add more material, then repair again.";
    if (current?.id === id) message.textContent = final;
    taskMessage("task", final);
    finishTask("task");
  } catch (error) {
    if (!ownsTask(id)) return;
    if (current?.id === id) message.textContent = error.message;
    taskMessage("task", error.message, true);
    finishTask("task");
  } finally {
    rebuilding = false;
    readiness(current?.id).catch(error => { message.textContent = error.message; });
  }
}
$("#rebuild").onclick = $("#repair-quick").onclick = repairSearch;

function geminiMessage(text = "", error = false) {
  $("#gemini-message").textContent = text;
  $("#gemini-message").classList.toggle("error", error);
}

function showKey(show) {
  $("#gemini_key").type = show ? "text" : "password";
  $("#gemini-toggle").textContent = show ? "Hide" : "Show";
  $("#gemini-toggle").setAttribute("aria-pressed", String(show));
  $("#gemini-toggle").setAttribute("aria-label", show ? "Hide Gemini key" : "Show Gemini key");
}

function geminiStatus(settings) {
  const texts = {"environment": "Set by the GEMINI_API_KEY environment variable.",
    "credential manager": "Saved in Windows Credential Manager.",
    ".env": "Set in the project's .env file."};
  $("#gemini_status").textContent = texts[settings.gemini_source] || "Not set.";
  $("#gemini-remove").disabled = settings.gemini_source !== "credential manager";
}

$("#gemini-toggle").onclick = () => showKey($("#gemini_key").type === "password");
$("#gemini-form").onsubmit = async event => {
  event.preventDefault();
  const input = $("#gemini_key");
  const button = $("#gemini-save");
  if (button.disabled) return;
  if (!input.value.trim()) return geminiMessage("Enter a Gemini key.", true);
  button.disabled = true;
  geminiMessage("Saving key…");
  try {
    const status = await api("/api/gemini/key", {key: input.value});
    input.value = "";
    showKey(false);
    geminiStatus(status);
    geminiMessage(status.gemini_source === "environment" ?
      "Key saved. The GEMINI_API_KEY environment variable is still in use." : "Key saved.");
  } catch (error) {
    geminiMessage(error.message, true);
  } finally {
    button.disabled = false;
  }
};
$("#gemini-test").onclick = async () => {
  const button = $("#gemini-test");
  if (button.disabled) return;
  button.disabled = true;
  geminiMessage("Testing connection…");
  try {
    const result = await api("/api/gemini/test", {});
    geminiMessage(result.message, result.status !== "ok");
  } catch (error) {
    geminiMessage(error.message, true);
  } finally {
    button.disabled = false;
  }
};
$("#gemini-remove").onclick = async () => {
  const button = $("#gemini-remove");
  if (button.disabled) return;
  button.disabled = true;
  geminiMessage("Removing saved key…");
  try {
    const status = await api("/api/gemini/key", {}, "DELETE");
    geminiStatus(status);
    geminiMessage(status.gemini_source ?
      "Saved key removed. " + $("#gemini_status").textContent : "Saved key removed.");
  } catch (error) {
    button.disabled = false;
    geminiMessage(error.message, true);
  }
};

async function openSettings(focusId = null) {
  drawer.close();
  if (!$("#preferences").open) openDialog($("#preferences"));
  $("#course-status").hidden = !current?.id;
  $("#storage-empty").hidden = !!current?.id;
  $("#course-name").textContent = current?.name || "";
  if (!rebuilding) {
    $("#rebuild").disabled = true;
    $("#recovery").textContent = "";
  }
  $("#gemini_key").value = "";
  showKey(false);
  geminiMessage();
  for (const key of ["indexed", "calibration", "storage", "local_models", "gemini_status",
    "storage-models", "storage-free"]) {
    $("#" + key).textContent = "Checking…";
  }
  renderStorage();
  $("#preferences [role=alert]").textContent = "";
  try {
    const [settings] = await Promise.all([api("/api/settings"), readiness(current?.id), checkSetup()]);
    geminiStatus(settings);
    $("#whisper_model").textContent = settings.whisper_model + " (installed by setup)";
    $("#embedding_model").textContent = settings.embedding_model + " (read-only)";
    $("#reranker_model").textContent = settings.reranker_model;
  } catch (error) {
    $("#preferences [role=alert]").textContent = error.message;
  }
  if (focusId) $("#" + focusId).focus?.();
}
$("#settings").onclick = () => openSettings();
$("#welcome-settings").onclick = () => openSettings();
$("#ai-settings").onclick = () => openSettings("ai-section");
$("#banner-storage").onclick = $("#open-storage-warning").onclick = () => openSettings("storage-section");

$("#open-storage").onclick = async () => {
  try {
    await api("/api/storage/open", current?.id ? {course_id: current.id} : {});
  } catch (error) {
    $("#preferences [role=alert]").textContent = error.message;
  }
};

$("#menu").onclick = () => {
  drawer.append($("#sidebar"));
  openDialog(drawer);
};
drawer.onclose = () => drawer.before($("#sidebar"));
for (const close of document.querySelectorAll(".close")) {
  close.onclick = () => close.closest("dialog").close();
}
for (const button of document.querySelectorAll(".add")) button.onclick = showUpload;
$("#start").onclick = () => current.id ? showUpload() : $("#new").click();
picker.onchange = () => selectCourse(Number(picker.value));
$("#home").onclick = () => selectCourse(current?.id);

document.addEventListener("keydown", event => {
  const target = event.target;
  const typing = target && (/^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName || "") || target.isContentEditable);
  if (viewer.open && !typing && !$("#pdf").hidden) {
    if (event.key === "ArrowLeft" && !$("#page-prev").disabled) {
      event.preventDefault();
      $("#page-prev").click();
      return;
    }
    if (event.key === "ArrowRight" && !$("#page-next").disabled) {
      event.preventDefault();
      $("#page-next").click();
      return;
    }
  }
  if (document.querySelector("dialog[open]")) return;
  if ((event.key === "/" && !typing) || ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k")) {
    if (!question.disabled) {
      event.preventDefault();
      question.focus();
    }
  }
});

async function init() {
  try {
    const {courses} = await api("/api/courses");
    courses.forEach(addCourse);
    const last = Number(localStorage.getItem("lastCourse"));
    await selectCourse(courses.find(c => c.course_id === last)?.course_id ?? courses[0]?.course_id);
  } catch (error) {
    reset("Could not load courses");
    status(error.message, true);
  }
}
init();
startSetup(true);
