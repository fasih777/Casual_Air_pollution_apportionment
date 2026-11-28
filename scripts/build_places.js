// Builds data/places/places.json for instant place search.
// Source: the all-the-cities npm package (GeoNames, CC BY 4.0).
// Usage: npm install all-the-cities@3 && node scripts/build_places.js
const fs = require("fs");
const path = require("path");
const cities = require("all-the-cities");

const IN_STATES = {
  "01": "Andaman and Nicobar Islands", "02": "Andhra Pradesh", "03": "Assam", "05": "Chandigarh",
  "06": "Dadra and Nagar Haveli and Daman and Diu", "07": "Delhi", "09": "Gujarat", "10": "Haryana",
  "11": "Himachal Pradesh", "12": "Jammu and Kashmir", "13": "Kerala", "14": "Lakshadweep", "16": "Maharashtra",
  "17": "Manipur", "18": "Meghalaya", "19": "Karnataka", "20": "Nagaland", "21": "Odisha", "22": "Puducherry",
  "23": "Punjab", "24": "Rajasthan", "25": "Tamil Nadu", "26": "Tripura", "28": "West Bengal", "29": "Sikkim",
  "30": "Arunachal Pradesh", "31": "Mizoram", "32": "Dadra and Nagar Haveli and Daman and Diu", "33": "Goa",
  "34": "Bihar", "35": "Madhya Pradesh", "36": "Uttar Pradesh", "37": "Chhattisgarh", "38": "Jharkhand",
  "39": "Uttarakhand", "40": "Telangana", "41": "Ladakh",
};

const countryName = new Intl.DisplayNames(["en"], { type: "region" });

const fold = (t) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "");

// Modern official names shown instead of older GeoNames spellings (old names stay searchable).
const RENAME = {
  "Dehra Dun": "Dehradun", "Bhubaneshwar": "Bhubaneswar", "Gurgaon": "Gurugram", "Cochin": "Kochi",
  "Mysore": "Mysuru", "Mangalore": "Mangaluru", "Belgaum": "Belagavi", "Allahabad": "Prayagraj",
  "Haora": "Howrah", "Raurkela": "Rourkela", "Gulbarga": "Kalaburagi", "Trivandrum": "Thiruvananthapuram",
  "Calicut": "Kozhikode", "Hubli": "Hubballi", "Shimoga": "Shivamogga", "Tumkur": "Tumakuru",
  "Bellary": "Ballari", "Bijapur": "Vijayapura",
};

// Older or informal names people still type.
const ALIASES = {
  "Bengaluru": ["Bangalore", "Blr"], "Mumbai": ["Bombay"], "Kolkata": ["Calcutta"], "Chennai": ["Madras"],
  "Puducherry": ["Pondicherry", "Pondy"], "Varanasi": ["Banaras", "Benaras", "Kashi"], "Pune": ["Poona"],
  "Vadodara": ["Baroda"], "Visakhapatnam": ["Vizag", "Vishakhapatnam"], "Hyderabad": ["Hyd"],
  "New Delhi": ["Delhi"], "Kanpur": ["Cawnpore"], "Shimla": ["Simla"], "Thiruvananthapuram": ["Trivandrum"],
  "Kozhikode": ["Calicut"], "Gurugram": ["Gurgaon"], "Kochi": ["Cochin", "Ernakulam"], "Mysuru": ["Mysore"],
  "Mangaluru": ["Mangalore"], "Belagavi": ["Belgaum"], "Prayagraj": ["Allahabad"], "Dehradun": ["Dehra Dun"],
  "Bhubaneswar": ["Bhubaneshwar"], "Howrah": ["Haora"], "Rourkela": ["Raurkela"], "Kalaburagi": ["Gulbarga"],
  "Hubballi": ["Hubli"], "Aurangabad": ["Chhatrapati Sambhajinagar", "Sambhajinagar"], "Osmanabad": ["Dharashiv"],
};

const keep = cities.filter((c) => c.country === "IN" || c.population >= 150000);
const places = keep.map((c) => {
  const plain = fold(c.name);
  const name = RENAME[plain] || plain;
  const a = [...new Set([...(ALIASES[name] || []), ...(plain !== name ? [plain] : []), ...(c.name !== plain ? [c.name] : [])])];
  return {
  n: name,
  a,
  s: c.country === "IN" ? IN_STATES[c.adminCode] || "" : "",
  c: countryName.of(c.country) || c.country,
  cc: c.country,
  lat: +c.loc.coordinates[1].toFixed(4),
  lon: +c.loc.coordinates[0].toFixed(4),
  p: c.population,
  };
});

const out = path.join(__dirname, "..", "data", "places", "places.json");
fs.writeFileSync(out, JSON.stringify({ source: "GeoNames via all-the-cities (CC BY 4.0)", places }));
console.log(`wrote ${places.length} places to ${out}`);
