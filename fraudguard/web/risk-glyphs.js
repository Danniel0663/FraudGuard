const marks = {
  habitual: 'M2 12h20M4 8v8m4-6v4m4-5v6m4-4v2m4-5v8',
  positive: 'M2 12h4l2-4 4 9 4-12 3 7h3M16 3v1',
  review: 'M9 6H5v4m10-4h4v4M5 14v4h4m10-4v4h-4m-6-6 2 2 4-4',
};

export function riskGlyph(name) {
  const namespace = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(namespace, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('class', 'risk-glyph');
  const path = document.createElementNS(namespace, 'path');
  path.setAttribute('d', marks[name]);
  svg.append(path);
  return svg;
}
