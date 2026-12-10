# Template self-test. Delete with the demo routes once real routes exist.

GET {{host}}/health
HTTP 200

POST {{host}}/demo/items
Content-Type: application/json
{"name": "pen", "qty": 3}
HTTP 201
[Captures]
id: jsonpath "$.id"
[Asserts]
jsonpath "$.name" == "pen"
jsonpath "$.qty" == 3

GET {{host}}/demo/items/{{id}}
HTTP 200
[Asserts]
jsonpath "$.name" == "pen"

GET {{host}}/demo/items/999999
HTTP 404
[Asserts]
header "Content-Type" contains "application/json"
jsonpath "$.error" isString

GET {{host}}/demo/items/abc
HTTP 400
[Asserts]
header "Content-Type" contains "application/json"
jsonpath "$.error" isString

# broken JSON must still produce the spec's error JSON, not axum's plain text
POST {{host}}/demo/items
Content-Type: application/json
`{"name": "pen",`
HTTP 400
[Asserts]
header "Content-Type" contains "application/json"
jsonpath "$.error" isString

# wrong type
POST {{host}}/demo/items
Content-Type: application/json
{"name": 5, "qty": 1}
HTTP 400
[Asserts]
jsonpath "$.error" isString

# float where int expected
POST {{host}}/demo/items
Content-Type: application/json
{"name": "pen", "qty": 1.5}
HTTP 400

# missing field
POST {{host}}/demo/items
Content-Type: application/json
{"name": "pen"}
HTTP 400

# wrong content type
POST {{host}}/demo/items
Content-Type: text/plain
`{"name": "pen", "qty": 1}`
HTTP 400
[Asserts]
header "Content-Type" contains "application/json"

# business rule
POST {{host}}/demo/items
Content-Type: application/json
{"name": "  ", "qty": 1}
HTTP 400

DELETE {{host}}/demo/items
HTTP 405
[Asserts]
header "Content-Type" contains "application/json"
jsonpath "$.error" isString

GET {{host}}/nope
HTTP 404
[Asserts]
jsonpath "$.error" isString
