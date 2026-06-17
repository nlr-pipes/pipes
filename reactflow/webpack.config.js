const path = require('path');

module.exports = {
  entry: {
    reactflow:          './src/index.jsx',
    projectPipeline:    './src/project-pipeline/index.jsx',
    projectRunPipeline: './src/project-run-pipeline/index.jsx',
  },
  output: {
    path: path.resolve(__dirname, 'dist'),
    filename: '[name].js',
  },
  module: {
    rules: [
      {
        test: /\.(js|jsx)$/,
        exclude: /node_modules/,
        use: {
          loader: 'babel-loader',
        },
      },
      {
        test: /\.css$/,
        use: ['style-loader', 'css-loader'],
      },
    ],
  },
  resolve: {
    extensions: ['.js', '.jsx'],
  },
};
