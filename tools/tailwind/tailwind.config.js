// サイトの CSS（backend/app/web/static/tailwind.css）を生成する設定。
// 以前はブラウザ上で CSS を組み立てる cdn.tailwindcss.com（本番利用は非推奨・約 300KB の
// スクリプト）を全ページで読み込んでいた。生成済みの CSS を配信して表示を速くする。
// テンプレート・JS のクラスを変えたら tools/build_css.sh を実行してコミットする。
module.exports = {
  content: [
    "../../backend/app/web/templates/**/*.html",
    "../../backend/app/web/static/**/*.js",
    "../../backend/app/**/*.py",
  ],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#f0f9ff",
          100: "#e0f2fe",
          400: "#38bdf8",
          500: "#0ea5e9",
          600: "#0284c7",
          700: "#0369a1",
          800: "#075985",
          900: "#0c4a6e",
        },
        ink: { 700: "#334155", 900: "#0f172a" },
      },
      fontFamily: { sans: ['"Noto Sans JP"', "sans-serif"] },
    },
  },
};
