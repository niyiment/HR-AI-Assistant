import type { Metadata } from "next";
import React from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "Enterprise HR & Operations AI Assistant",
  description:
    "Governance-first RAG Policy Assistant powered by FastAPI, pgvector, and Google Gemini.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}): React.JSX.Element {
  return (
    <html lang="en" data-theme="light">
      <body>
        <div className="app-shell">{children}</div>
      </body>
    </html>
  );
}
