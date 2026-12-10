/** @type {import('tailwindcss').Config} */
module.exports = {
  content: {
    relative: true, // paths below are relative to this config file
    files: ["../pages/**/*.html", "../static/js/**/*.js"],
  },
  theme: {
    extend: {},
  },
  plugins: [],
};
