import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Chat } from "./Chat";
import "./styles.css";

const chatToken = location.pathname.match(/^\/c\/([\w.]+)$/)?.[1];

createRoot(document.getElementById("root")!).render(
  <StrictMode>{chatToken ? <Chat token={chatToken} /> : <App />}</StrictMode>,
);
