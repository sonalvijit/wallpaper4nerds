const startButton = document.getElementById("start");
const urlInput = document.getElementById("url");
const errorBox = document.getElementById("error");
const progress = document.getElementById("progress");
const statusText = document.getElementById("status");
const stateText = document.getElementById("state");
const bar = document.getElementById("bar");
const filesList = document.getElementById("files");

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

startButton.addEventListener("click", async () => {
  errorBox.textContent = "";
  filesList.innerHTML = "";
  if (!urlInput.value.trim()) {
    errorBox.textContent = "Paste an Instagram URL first.";
    return;
  }
  startButton.disabled = true;
  progress.classList.remove("hidden");
  statusText.textContent = "Submitting";
  stateText.textContent = "Creating download job…";
  bar.style.width = "8%";

  try {
    const response = await fetch("/api/jobs", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({url: urlInput.value.trim()})
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not start download.");

    let finished = false;
    while (!finished) {
      await sleep(1200);
      const statusResponse = await fetch(`/api/jobs/${data.id}`);
      const job = await statusResponse.json();
      if (!statusResponse.ok) throw new Error(job.error || "Could not read job status.");

      statusText.textContent = job.status.toUpperCase();
      stateText.textContent = job.message;
      bar.style.width = job.status === "completed" ? "100%" :
                        job.status === "failed" ? "100%" :
                        job.status === "running" ? "65%" : "20%";

      if (job.status === "completed") {
        filesList.innerHTML = "";
        for (const file of job.files) {
          const encodedPath = file.split("/").map(encodeURIComponent).join("/");
          const previewUrl = `/media/${job.id}/${encodedPath}`;
          const downloadUrl = `/downloads/${job.id}/${encodedPath}`;
          const extension = file.split(".").pop().toLowerCase();
          const card = document.createElement("li");
          card.className = "media-card";

          if (["jpg", "jpeg", "png", "webp", "gif"].includes(extension)) {
            const img = document.createElement("img");
            img.src = previewUrl;
            img.alt = file.split("/").pop();
            img.loading = "lazy";
            img.className = "media-preview";
            img.addEventListener("error", () => {
              img.replaceWith(document.createTextNode("Image preview unavailable"));
            });
            card.appendChild(img);
          } else if (["mp4", "webm", "mov"].includes(extension)) {
            const video = document.createElement("video");
            video.src = previewUrl;
            video.controls = true;
            video.preload = "metadata";
            video.className = "media-preview";
            card.appendChild(video);
          } else {
            const note = document.createElement("div");
            note.className = "file-placeholder";
            note.textContent = "File";
            card.appendChild(note);
          }

          const filename = document.createElement("div");
          filename.className = "media-filename";
          filename.textContent = file.split("/").pop();
          const link = document.createElement("a");
          link.href = downloadUrl;
          link.textContent = "Download";
          link.className = "download-link";
          card.append(filename, link);
          filesList.appendChild(card);
        }
        finished = true;
      } else if (job.status === "failed") {
        finished = true;
      }
    }
  } catch (error) {
    errorBox.textContent = error.message;
  } finally {
    startButton.disabled = false;
  }
});
