// Runs in a web page after a press that loaded nothing: the labels of fields the
// page says are still missing or wrong.
() => Array.from(document.querySelectorAll("input:invalid, select:invalid, textarea:invalid"))
  .filter((el) => el.type !== "hidden")
  .slice(0, 6)
  .map((el) => ((el.labels && el.labels[0] && el.labels[0].innerText) || el.name || "a field").trim().slice(0, 60))
