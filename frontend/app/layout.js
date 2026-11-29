import "./globals.css";

export const metadata = {
  title: "Local Recruitment AI — 1.3M-Ready Cold-Start Job Matcher",
  description:
    "100% Local 3-DB Recruitment Platform: SQLite JSON + FTS5 BM25 + FAISS all-MiniLM-L6-v2 + NetworkX Skill Graph.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
