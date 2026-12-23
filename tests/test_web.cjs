const test = require("node:test");
const assert = require("node:assert/strict");
const { fmt, parseTime, parse, readId } = require("../web/study.js");
test("timestamp parsing", () => {
  assert.equal(fmt(606), "10:06");
  assert.equal(parseTime("10:06"), 606);
  assert.equal(parseTime("606"), 606);
  assert.equal(parseTime("1:00:02"), 3602);
  assert.equal(parseTime("09:64"), null);
});
test("YouTube only", () => {
  assert.equal(readId("https://youtu.be/FtN3BYH2Zes?t=606"), "FtN3BYH2Zes");
  assert.equal(
    readId("https://www.youtube.com/watch?v=XB4MIexjvY0"),
    "XB4MIexjvY0",
  );
  assert.equal(readId("https://other.example/watch?v=XB4MIexjvY0"), null);
});
test("caption imports", () => {
  const data = [[10, 20, "Text"]];
  assert.deepEqual(parse("1\n00:00:10,000 --> 00:00:20,000\nText\n"), data);
  assert.deepEqual(parse("WEBVTT\n\n00:10.000 --> 00:20.000\nText\n"), data);
  assert.deepEqual(
    parse('[{"start_time":10,"end_time":20,"text":"Text"}]'),
    data,
  );
  assert.throws(() => parse("not a caption"));
});
