// Tests format times in a fixed zone so results match on every machine;
// the app itself uses the browser's own zone.
process.env.TZ = 'UTC';

export default {
  testEnvironment: 'node',
  extensionsToTreatAsEsm: ['.jsx'],
  transform: {
    '^.+\\.jsx$': './tests/jsx-transformer.mjs',
  },
  moduleNameMapper: {
    '\\.css$': '<rootDir>/tests/style-mock.mjs',
  },
};
