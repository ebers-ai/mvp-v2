declare module "js-yaml" {
  export function load(str: string, opts?: unknown): unknown;
  const yaml: { load: typeof load };
  export default yaml;
}
