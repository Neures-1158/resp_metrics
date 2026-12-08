document.addEventListener("keydown", (event) => {
  if (event.defaultPrevented || event.repeat || event.isComposing ||
      event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
    return;
  }
  const reason = document.getElementById("reason");
  const exclusionMenu = document.getElementById("exclude-menu");
  const confirming = event.key === "Enter" && event.target === reason;
  if (!confirming && event.target instanceof Element && (
    event.target.isContentEditable ||
    event.target.closest("input, textarea, select, summary, [role=combobox], [role=listbox], [role=option], [role=slider], [role=radio]")
  )) {
    return;
  }

  if (event.key === "e" && exclusionMenu && !exclusionMenu.closest("[hidden]")) {
    event.preventDefault();
    exclusionMenu.open = true;
    reason?.focus();
    return;
  }

  const buttonId = confirming ? "exclude-cycle" : {
    ArrowLeft: "previous",
    ArrowRight: "next",
    a: "accept-cycle",
  }[event.key];
  const button = buttonId && document.getElementById(buttonId);
  if (!button || button.disabled || button.closest("[hidden]")) {
    return;
  }
  event.preventDefault();
  button.click();
  if (confirming && reason.value.trim()) {
    exclusionMenu.open = false;
    document.getElementById("accept-cycle")?.focus();
  }
});
