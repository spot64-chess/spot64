### Security

- For contributors: CI and release builds use Node.js 26, run the pnpm setup step on Node.js 24, and build the Windows engines with MSYS2 UCRT64, so the engines use the Windows Universal C Runtime instead of the deprecated msvcrt.dll.
