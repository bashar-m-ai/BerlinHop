"""Demo trip, shown only when real routing is unavailable. Clearly labelled as demo in the app."""

DEMO_PLAN = {
 "demo": True,
 "departure": "",
 "from": {
  "name": "Frankfurter Allee",
  "lat": 52.524,
  "lon": 13.4868
 },
 "to": {
  "name": "Graefestraße",
  "lat": 52.4925,
  "lon": 13.4195
 },
 "recommendation": "easier",
 "recommended": "combo-1",
 "problems": [],
 "options": [
  {
   "type": "bike_tram",
   "title": "Your bike + M13",
   "minutes": 33,
   "cycling_minutes": 15,
   "departure": "",
   "arrival": "",
   "live": False,
   "experimental": True,
   "board": {
    "id": "demo1",
    "name": "Möllendorffstr./Storkower Str.",
    "lat": 52.5262,
    "lon": 13.4856
   },
   "alight": {
    "id": "demo2",
    "name": "S Warschauer Str.",
    "lat": 52.5058,
    "lon": 13.4497
   },
   "legs": [
    {
     "mode": "bike",
     "line": None,
     "from": "Frankfurter Allee",
     "to": "Möllendorffstr./Storkower Str.",
     "minutes": 3,
     "metres": 700,
     "departure": "",
     "arrival": "",
     "live": False,
     "delay_min": None,
     "bike_on_board": False,
     "coords": [
      [
       13.4868,
       52.524
      ],
      [
       13.4856,
       52.5262
      ]
     ]
    },
    {
     "mode": "wait",
     "line": "M13",
     "from": "Möllendorffstr./Storkower Str.",
     "to": "Möllendorffstr./Storkower Str.",
     "minutes": 3,
     "departure": "",
     "arrival": "",
     "live": False,
     "delay_min": None,
     "bike_on_board": False,
     "coords": []
    },
    {
     "mode": "tram",
     "line": "M13",
     "from": "Möllendorffstr./Storkower Str.",
     "to": "S Warschauer Str.",
     "direction": "S Warschauer Str.",
     "minutes": 15,
     "departure": "",
     "arrival": "",
     "live": False,
     "delay_min": None,
     "bike_on_board": True,
     "coords": [
      [
       13.4856,
       52.5262
      ],
      [
       13.4878,
       52.514
      ],
      [
       13.4705,
       52.5122
      ],
      [
       13.4572,
       52.5104
      ],
      [
       13.4497,
       52.5058
      ]
     ]
    },
    {
     "mode": "bike",
     "line": None,
     "from": "S Warschauer Str.",
     "to": "Graefestraße",
     "minutes": 12,
     "metres": 2900,
     "departure": "",
     "arrival": "",
     "live": False,
     "delay_min": None,
     "bike_on_board": False,
     "coords": [
      [
       13.4497,
       52.5058
      ],
      [
       13.4455,
       52.5021
      ],
      [
       13.4322,
       52.4996
      ],
      [
       13.4195,
       52.4925
      ]
     ]
    }
   ],
   "id": "combo-1",
   "label": "fastest",
   "wait_minutes": 3,
   "transfers": 0,
   "cycling_metres": 3600
  },
  {
   "type": "cycle",
   "title": "Cycle all the way",
   "minutes": 35,
   "cycling_minutes": 35,
   "departure": "",
   "arrival": "",
   "live": False,
   "experimental": False,
   "legs": [
    {
     "mode": "bike",
     "line": None,
     "from": "Frankfurter Allee",
     "to": "Graefestraße",
     "minutes": 35,
     "metres": 8100,
     "departure": "",
     "arrival": "",
     "live": False,
     "delay_min": None,
     "bike_on_board": False,
     "coords": [
      [
       13.4868,
       52.524
      ],
      [
       13.47,
       52.51
      ],
      [
       13.4455,
       52.5021
      ],
      [
       13.4195,
       52.4925
      ]
     ]
    }
   ],
   "id": "cycle",
   "label": "bike_only",
   "wait_minutes": 0,
   "transfers": 0,
   "cycling_metres": 8100
  },
  {
   "type": "transit",
   "title": "Public transport · U5",
   "minutes": 44,
   "cycling_minutes": 0,
   "departure": "",
   "arrival": "",
   "live": False,
   "experimental": False,
   "legs": [
    {
     "mode": "walk",
     "line": None,
     "from": "Frankfurter Allee",
     "to": "U Frankfurter Allee",
     "minutes": 6,
     "departure": "",
     "arrival": "",
     "live": False,
     "delay_min": None,
     "bike_on_board": False,
     "coords": [
      [
       13.4868,
       52.524
      ],
      [
       13.4752,
       52.5146
      ]
     ]
    },
    {
     "mode": "subway",
     "line": "U5",
     "from": "U Frankfurter Allee",
     "to": "S+U Alexanderplatz",
     "minutes": 11,
     "departure": "",
     "arrival": "",
     "live": False,
     "delay_min": None,
     "bike_on_board": False,
     "coords": [
      [
       13.4752,
       52.5146
      ],
      [
       13.412,
       52.5219
      ]
     ]
    },
    {
     "mode": "subway",
     "line": "U8",
     "from": "S+U Alexanderplatz",
     "to": "U Schönleinstr.",
     "minutes": 14,
     "departure": "",
     "arrival": "",
     "live": False,
     "delay_min": None,
     "bike_on_board": False,
     "coords": [
      [
       13.412,
       52.5219
      ],
      [
       13.4224,
       52.4932
      ]
     ]
    },
    {
     "mode": "walk",
     "line": None,
     "from": "U Schönleinstr.",
     "to": "Graefestraße",
     "minutes": 5,
     "departure": "",
     "arrival": "",
     "live": False,
     "delay_min": None,
     "bike_on_board": False,
     "coords": [
      [
       13.4224,
       52.4932
      ],
      [
       13.4195,
       52.4925
      ]
     ]
    }
   ],
   "id": "transit",
   "label": "transit_only",
   "wait_minutes": 2,
   "transfers": 1,
   "cycling_metres": 0
  }
 ]
}
