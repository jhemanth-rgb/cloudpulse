import nextCoreWebVitals from "eslint-config-next/core-web-vitals";
import nextTypescript from "eslint-config-next/typescript";

const eslintConfig = [
  {
    ignores: [".next/**", "out/**", "build/**", "next-env.d.ts"],
  },
  ...nextCoreWebVitals,
  ...nextTypescript,
  {
    rules: {
      // Async API fetch helpers invoked inside useEffect are standard Next.js client patterns.
      "react-hooks/set-state-in-effect": "off",
    },
  },
];

export default eslintConfig;
