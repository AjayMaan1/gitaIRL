import { WebpackOverrideFn } from "@remotion/bundler";

/**
 * Webpack configuration override for bundle size optimization.
 * Enables tree-shaking and removes unused exports.
 */
export const webpackOverride: WebpackOverrideFn = (config) => {
  return {
    ...config,
    optimization: {
      ...config.optimization,
      usedExports: true,
      sideEffects: false,
    },
  };
};
