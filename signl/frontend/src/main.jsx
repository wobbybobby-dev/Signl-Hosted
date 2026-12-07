import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App.jsx";
import "./index.css";

try {
  if (localStorage.getItem("signl-motion") === "off") document.documentElement.classList.add("reduce-motion");
} catch {
  /* storage unavailable: keep animations on */
}

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>
);
