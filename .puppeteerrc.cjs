// Puppeteer is pulled in transitively by @mermaid-js/mermaid-cli.
// The base image already ships Google Chrome, so skip the ~650MB browser
// download on install and point Puppeteer at the system binary.
module.exports = {
  skipDownload: true,
  executablePath: "/usr/local/bin/google-chrome",
};
