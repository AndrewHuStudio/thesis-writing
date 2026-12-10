const paths = {
  plan: 'M2 2h12v12H2zM7 2v6h3M7 11v3M12 8h2',
  clipboard: 'M5 3H3v11h10V3h-2M5 2h6v3H5zM5.5 8h5m-5 3h5',
  refine: 'M5 2H2v3m9-3h3v3m0 6v3h-3m-9-3v3h3m0-6 2 2 4-4',
  brief: 'M3 1.5h6l4 4v9H3zM9 1.5v4h4M8 12V7M5.8 9.2 8 7l2.2 2.2',
  image: 'M2 2h12v12H2zM2 11l4-4 3 3 2-2 3 3M11 5h.01',
  redline: 'M8 2l6 4-2.2 7H4.2L2 6z',
  setback: 'M5 2H2v3m9-3h3v3m0 6v3h-3m-9-3v3h3M5 5h6v6H5z',
  entrance: 'M13 6.5c0 3-5 7.5-5 7.5S3 9.5 3 6.5a5 5 0 1 1 10 0ZM10 6.5a2 2 0 1 0-4 0 2 2 0 0 0 4 0Z',
  add: 'M8 2.5v11M2.5 8h11',
  send: 'M8 13V3M3.5 7.5 8 3l4.5 4.5',
  close: 'm4 4 8 8m0-8-8 8',
  expand: 'M6 3H3v3m7-3h3v3m0 4v3h-3m-4 0H3v-3',
  collapse: 'M3 6h3V3m4 0v3h3m0 4h-3v3m-4 0v-3H3',
  previous: 'm9.5 3.5-4.5 4.5 4.5 4.5',
  next: 'm6.5 3.5 4.5 4.5-4.5 4.5',
  checkCircle: 'M14 8a6 6 0 1 1-12 0 6 6 0 0 1 12 0ZM5.5 8l1.7 1.7L10.7 6',
}

export function Icon({ name }: { name: keyof typeof paths }) {
  return (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.3"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={paths[name]} />
    </svg>
  )
}
