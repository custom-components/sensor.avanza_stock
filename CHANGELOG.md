# Changelog

## [2.1.1](https://github.com/custom-components/sensor.avanza_stock/compare/v2.1.0...v2.1.1) (2026-12-31)


### Bug Fixes

* use async_get_device_by_identifier when removing a holding ([#250](https://github.com/custom-components/sensor.avanza_stock/issues/250)) ([11b5336](https://github.com/custom-components/sensor.avanza_stock/commit/11b53360ee92faaae5b83530d87332f0d5c75884))

## [2.1.0](https://github.com/custom-components/sensor.avanza_stock/compare/v2.0.1...v2.1.0) (2026-12-25)


### Features

* track several holdings of one instrument ([#242](https://github.com/custom-components/sensor.avanza_stock/issues/242)) ([9cc36bb](https://github.com/custom-components/sensor.avanza_stock/commit/9cc36bbcba21ecbbbae7025569b9f58c0b6b0a06))


### Bug Fixes

* bound concurrent Avanza API fetches ([#246](https://github.com/custom-components/sensor.avanza_stock/issues/246)) ([4446de1](https://github.com/custom-components/sensor.avanza_stock/commit/4446de19bb5cc6d61ec78948548b280c1a662954)), refs [#240](https://github.com/custom-components/sensor.avanza_stock/issues/240)
* require Home Assistant 2024.12 or newer ([#248](https://github.com/custom-components/sensor.avanza_stock/issues/248)) ([ab4fb3b](https://github.com/custom-components/sensor.avanza_stock/commit/ab4fb3b40fa0a2415d5f971ea3c1052fe713a584))

## [2.0.1](https://github.com/custom-components/sensor.avanza_stock/compare/v2.0.0...v2.0.1) (2026-12-11)


### Bug Fixes

* make config flow serializable and restore lost options ([#235](https://github.com/custom-components/sensor.avanza_stock/issues/235)) ([209902d](https://github.com/custom-components/sensor.avanza_stock/commit/209902d3cf40ee5158e6ee6ef284eee1b5876036))

## [2.0.0](https://github.com/custom-components/sensor.avanza_stock/compare/v1.6.0...v2.0.0) (2026-12-11)


### ⚠ BREAKING CHANGES

* The single sensor and its attributes are gone. Each value is now its own entity, and configuration moves to a config entry.
* Attributes now follow the new Avanza API shape. Consumers relying on old attribute aliases must migrate to the new fields. The next release will be 2.0.0.

### Features

* allow release-pleaae to create labels ([8f2e47c](https://github.com/custom-components/sensor.avanza_stock/commit/8f2e47cc597a858bf952e22d038e673fed14e141))
* replace attribute sensor with config entry and sensors ([#229](https://github.com/custom-components/sensor.avanza_stock/issues/229)) ([90c0188](https://github.com/custom-components/sensor.avanza_stock/commit/90c0188a60570030508d0d19cdcf1be7ffecbb22))
* use Avanza split endpoints with pyavanza 0.9.0 ([acc0d63](https://github.com/custom-components/sensor.avanza_stock/commit/acc0d6331fe73dec845cc3bf0a9a31d28e8febfe))


### Bug Fixes

* bootstrap release-please manifest ([22ed818](https://github.com/custom-components/sensor.avanza_stock/commit/22ed8181f3221625aa18f45b138e9b225c561e43))
* do not use deprecated release-please ([9f90a0c](https://github.com/custom-components/sensor.avanza_stock/commit/9f90a0c34c37b3ed4916075ae07ea85b5c28a139))
* fetch tags ([6051a99](https://github.com/custom-components/sensor.avanza_stock/commit/6051a99cb0903470ca09c5be7351b77c74bbb47b))
* release-please config ([5415079](https://github.com/custom-components/sensor.avanza_stock/commit/5415079f1317e6730028d3775fd4c0d1cf090997))
* release-please version ([bcd429e](https://github.com/custom-components/sensor.avanza_stock/commit/bcd429e73314d99ebc499e09bd11e7c1a8873cfb))
* trailing whitespace ([e75c36d](https://github.com/custom-components/sensor.avanza_stock/commit/e75c36d822851d7201b9bef23f3e6cc9995988b6))
