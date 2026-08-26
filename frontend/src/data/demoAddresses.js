/** Live-pipeline examples. Each one is submitted to POST /api/resolve — not mock results. */
export const LIVE_EXAMPLES = [
  {
    label: 'Vatsa Sikhara · Simhachalam',
    city: 'Visakhapatnam',
    address: 'Vatsa Sikhara, Padmavathi Nagar 3rd Lane, Simhachalam, Visakhapatnam, 530047',
    latitude: 17.7752833,
    longitude: 83.2310644,
    note: 'Exact VATSA SIKHARA landmark GPS from the supplied Google Maps location.',
  },
  {
    label: 'Hyderabad apartment',
    city: 'Hyderabad',
    address: 'Flat 302, Sri Sai Residency, Kukatpally, Hyderabad 500072',
    note: 'Structured address resolved against the India Post directory and OSM.',
  },
  {
    label: 'Landmark relative',
    city: 'Visakhapatnam',
    address: 'Opposite Ganesh Temple, near Ramesh Colony, Madhurawada, Visakhapatnam 530048',
    note: 'Relation + landmark matched to live OpenStreetMap features.',
  },
  {
    label: 'Wrong pincode',
    city: 'Visakhapatnam',
    address: 'Near City Center Mall, Madhurawada, Visakhapatnam 500034',
    note: '500034 is Hyderabad; directory should correct toward 530048.',
  },
  {
    label: 'Missing pincode',
    city: 'Jaipur',
    address: 'Near Vaishali Statue, Vaishali Nagar, Jaipur',
    note: 'Pincode inferred from locality in the India Post dataset.',
  },
  {
    label: 'Hinglish',
    city: 'Chandigarh',
    address: 'Mandir ke samne wali gali, Sector 22, Chandigarh 160022',
    note: 'Hinglish spatial phrase parsed without requiring an LLM.',
  },
  {
    label: 'Transliterated',
    city: 'Lucknow',
    address: 'Ganesh mandir ke paas, Gomti Nagar, Lucknow',
    note: 'Romanised Hindi landmark phrase with Nominatim/OSM fallback.',
  },
  {
    label: 'Devanagari',
    city: 'Lucknow',
    address: 'गणेश मंदिर के पास, गोमती नगर, लखनऊ 226010',
    note: 'Regional-script input; live OSM regional names.',
  },
  {
    label: 'Ambiguous landmark',
    city: 'Hyderabad',
    address: 'Near Sai Baba Temple, Madhapur, Hyderabad 500081',
    note: 'Pincode context disambiguates among same-name temples.',
  },
  {
    label: 'Vague locality',
    city: 'Bengaluru',
    address: 'Shop 4, near bus stand, Bengaluru 560001',
    note: 'Weak locality; confidence should drop rather than guess a shop.',
  },
  {
    label: 'No city or pin',
    city: 'India-wide',
    address: 'Near Hanuman Mandir, Station Road',
    note: 'Ambiguous nationwide; expect LOW confidence, no silent guess.',
  },
]
