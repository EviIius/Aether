import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router/dom";
import { router } from "./router";
import { registerPWA } from "./lib/pwa";
import { watchPresence } from "./lib/push";
import "./styles/fonts.css";
import "./styles/globals.css";
import "./styles/premium.css";
import "./styles/slides.css";
import "./styles/things.css";
import "./styles/word.css";
import "./styles/sheet.css";
import "./styles/reader.css";
import "./styles/craft.css";
import "./styles/format.css";
import "./styles/composer.css";
import "./styles/shell.css";
import "./styles/thread.css";
import "./styles/answer.css";
import "./styles/deck.css";
import "./styles/settings.css";
import "./styles/forms.css";
import "./styles/edits.css";
import "./styles/steps.css";
import "./styles/schedule.css";
import "./styles/projects.css";
import "./styles/meetings.css";
import "./styles/speech.css";
import "./styles/talk.css";
import "./styles/palettes.css";
import "./styles/aero.css";
import "./styles/industrial.css";
import "./styles/motion.css";
import "./styles/prose.css";
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);

void registerPWA();
watchPresence();
// A tapped notification asks the open app to show its chat.
navigator.serviceWorker?.addEventListener("message", (event) => {
  const url = event.data?.type === "OPEN" ? event.data.url : null;
  if (typeof url === "string" && url.startsWith("/") && !url.startsWith("//"))
    void router.navigate(url);
});
