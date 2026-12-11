import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./index.css";
import { markDocument } from "./lib/i18n";

markDocument(); // <html lang> from the language chosen last time

const root = document.getElementById("root");
if (!root) throw new Error("index.html is missing <div id='root'>");

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
