// Prototype mock-up: lists the chosen file's name and size in the browser only.
// Nothing is sent to the server or stored. File names are written with textContent (never HTML).
(function () {
  function show(zone, files) {
    var list = zone.parentNode.querySelector(".mock-list");
    if (!list) { return; }
    while (list.firstChild) { list.removeChild(list.firstChild); }
    Array.prototype.forEach.call(files, function (file) {
      var item = document.createElement("li");
      item.textContent = file.name + " (" + Math.max(1, Math.round(file.size / 1024)) +
        " KB): mock-up only, not uploaded";
      list.appendChild(item);
    });
  }
  document.querySelectorAll(".dropzone").forEach(function (zone) {
    var input = zone.querySelector("input[type=file]");
    ["dragenter", "dragover"].forEach(function (name) {
      zone.addEventListener(name, function (event) { event.preventDefault(); zone.classList.add("over"); });
    });
    ["dragleave", "drop"].forEach(function (name) {
      zone.addEventListener(name, function () { zone.classList.remove("over"); });
    });
    zone.addEventListener("drop", function (event) {
      event.preventDefault();
      if (event.dataTransfer && event.dataTransfer.files) { show(zone, event.dataTransfer.files); }
    });
    if (input) { input.addEventListener("change", function () { show(zone, input.files); }); }
  });
})();
