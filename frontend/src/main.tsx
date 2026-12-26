import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Chat } from "./Chat";
import { Console } from "./Console";
import { Guard } from "./ui";
import "@fontsource-variable/anek-latin";
import "@fontsource-variable/anek-devanagari";
import "@fontsource-variable/anek-tamil";
import "./styles.css";

const chatToken = location.pathname.match(/^\/c\/([\w.]+)$/)?.[1];

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Guard>{chatToken ? <Chat token={chatToken} /> : location.pathname === "/console" ? <Console /> : <App />}</Guard>
  </StrictMode>,
);
