# openbook-installd protocol (ANAL-191)

The installer app (`OpenBookInstaller`, `org.openbook.installer`) talks to the install engine's daemon,
`openbook-install daemon` (init service `openbook_installd`, started only when `ro.boot.openbook.live=1`), over a
UNIX stream socket that init creates: `/dev/socket/openbook_installd`. In Java/Kotlin:
`LocalSocket().connect(LocalSocketAddress("openbook_installd", LocalSocketAddress.Namespace.RESERVED))`.
SELinux lets only `platform_app` connect.

Framing: one JSON object per line (UTF-8, `\n`-terminated), both ways. Every request carries an integer `id`; every
message the daemon sends for that request carries the same `id`. A request gets exactly one final message
(`"ok": true|false`); `apply` and `attach` send `event` messages before it. The daemon serves one connection at a
time; a second connection waits. Requests on one connection are handled in order.

Errors: `{"id": N, "ok": false, "code": "short_code", "error": "Human-readable sentence."}`.
Codes: `bad_request`, `busy` (an install is running), `no_source` (not booted from an OpenBook stick, or its
manifest is missing or unreadable), `no_target`, `not_eligible`, `plan_changed`, `confirm_mismatch`,
`power`, `io`, `internal`, `no_addon` (a requested add-on is not catalogued by this image, or the stick does not carry
all of its files at the catalogued sizes; ANAL-210). The Google apps step (ANAL-211,
`gapps_check` below) adds `refused`, `not_a_package`, `no_package`, `no_gapps` (the plan names a package that is not
staged, or changed), `gapps_clash` (the package adds a file the image has), `gapps_not_confirmed`.

A `not_eligible` error also carries `"why"`, the reason code: one of the `why` codes of `disks`, or
`boot_partition_full`. When the reason is that the layout does not fit (`too_small`, `no_space`) it carries
`"need_bytes"` and `"have_bytes"` too, and `error` is a sentence that names both numbers; for the other reasons
`error` repeats the code.

All sizes are bytes (integers). Strings from the engine (model names, details) are not localised; the app
localises everything it renders from ids and states.

## hello
`{"id":1,"cmd":"hello"}` →
```json
{"id":1,"ok":true,"version":1,"live":true,"selinux":"enforcing",
 "boot_disk":{"name":"sda","by_id":"usb-SanDisk_Ultra_4C53...-0:0","model":"SanDisk Ultra","size_bytes":30752636928},
 "source":{"label":"openbook-live-20261017x","fingerprint":"OpenBook/anybook_g14_x86_64/...","ok":true,"why":null},
 "efivars":true,
 "power":{"ac":true,"battery_pct":87},
 "logs_on_stick":true,
 "addons":[{"name":"microg","title":"Google services compatibility (microG)","version":"0.3.17.252432",
            "bytes":112345874,"on_stick":true,"why":null}],
 "job":null}
```
`source.ok` false (with `why`) means installing is impossible from this boot (e.g. no install data on the stick).
`addons` (ANAL-210): every app add-on this image catalogues (`/system_ext/etc/openbook/addons/<name>.json`), with
`on_stick` true when the stick's EFI partition holds every catalogued file in `openbook/addons/<name>/` at the
catalogued size (the sha256 is checked in `apply`'s `check_source`). The wizard offers only add-ons that are on the
stick, each behind its own switch, off by default. The same list: `openbook-install addons`.
`power` is the daemon's reading of the power supplies: `ac` (a charger is connected) and `battery_pct`, null
without a battery. `power` itself is null when the daemon cannot read the supplies: on Android only the health HAL
may read them, so the app reads them (BatteryManager) and sends them with `apply`. `job` is null, or the `status`
object below while an install runs or after it finished.

## hwinfo
What this boot found in the PC: facts only. Nothing in it judges the PC, and nothing in it decides whether an
install may go ahead. `{"id":2,"cmd":"hwinfo"}` →
```json
{"id":2,"ok":true,"hw":{
  "schema":"openbook-hwinfo/2",
  "machine":{"vendor":"ASUSTeK COMPUTER INC.","product":"ROG Zephyrus G14 GA403WR","board":"GA403WR",
             "firmware":"UEFI","secure_boot":"off","ram_bytes":33554432000,"cpu":"AMD Ryzen AI 9 HX 370"},
  "components":[
    {"id":"cpu","state":"ready","value":"AMD Ryzen AI 9 HX 370","detail":"12 cores, 24 threads · amd-pstate-epp"},
    {"id":"gpu","state":"ready","value":"AMD Radeon 890M","detail":"amdgpu"},
    {"id":"display","state":"unknown","value":"","detail":"not_readable"},
    {"id":"wifi","state":"ready","value":"MediaTek MT7925","detail":"mt7925e · wlan0 · Bluetooth hci0"},
    {"id":"touchpad","state":"unknown","value":"","detail":"not_readable"},
    {"id":"storage","state":"ready","value":"SK hynix PVC10","detail":"NVMe · 1.0 TB"},
    {"id":"audio","state":"limited","value":"Realtek ALC285 + CS35L56","detail":"speaker_tuning_missing"},
    {"id":"sleep","state":"limited","value":"s2idle","detail":"s0i3_not_reached"},
    {"id":"dgpu","state":"off","value":"NVIDIA GeForce RTX 5070 Ti Laptop GPU","detail":"powered_down"},
    {"id":"battery","state":"unknown","value":"","detail":"not_readable"}
  ]}}
```
`machine`: `firmware` is `UEFI`, `BIOS` or `unknown`; `secure_boot` is `off` on a live boot (it came through
OpenBook's unsigned loader) and `unknown` otherwise; `ram_bytes` is 0 and a string is empty when the daemon could
not read it.

Component ids (fixed order): `cpu`, `gpu`, `display`, `wifi`, `touchpad`, `storage`, `audio`, `sleep`, `dgpu`,
`battery`. States:
- `ready`: found and driven.
- `limited`: works with a known gap; `detail` is a reason code.
- `off`: deliberately switched off.
- `missing`: the daemon looked where the part would show and it was not there (`not_found`), or it is there
  without a driver (`no_driver`).
- `unknown`, always with `detail` `not_readable`: the daemon could not look. A part it could not read is never
  reported `missing`.

On a live Android boot the daemon does not read the input devices, and SELinux may keep it from the DRM
connectors' state and from the power supplies: `touchpad` comes back `unknown` there, and so do `display` and
`battery` when their files cannot be read. The app reads those three itself (DisplayManager, InputManager,
BatteryManager) and sends its readings with `save_report`. There the daemon also lists graphics and Wi-Fi only by
their drivers (DRM cards, wireless network interfaces), so for `gpu` and `wifi` `missing` with `not_found` means
that none with a driver was found.

Left out: `dgpu` when no second GPU was found, `battery` when the supplies were read and none of them is a battery
(a desktop), and `sleep` unless the model has a measured entry (the GA403WR: `limited`, `s0i3_not_reached`; `value`
is this boot's sleep mode when it can be read).

Reason codes in `detail` the app turns into sentences: `speaker_tuning_missing`, `powered_down`,
`software_rendering` (a VM or a GPU without an accelerated driver: drawn in software), `firmware_display` (no driver
for the graphics chip, so the desktop is on the picture the firmware set up), `no_driver`, `not_found`,
`not_readable`, `s0i3_not_reached` (sleep works, the deepest state not yet), `charging`, `on_battery`. Any other
`detail` is shown as is. The same object: `openbook-install hwinfo`.

## disks
`{"id":3,"cmd":"disks"}` →
```json
{"id":3,"ok":true,"disks":[
 {"name":"nvme0n1","by_id":"nvme-SK_hynix_PVC10_AN0BS4F2A","model":"SK hynix PVC10","vendor":"",
  "serial":"AN0BS4F2A","wwn":"eui.ace42e0035a1b2c3","size_bytes":1024209543168,"sector_size":512,
  "bus":"nvme","removable":false,"read_only":false,"boot_disk":false,
  "table":"gpt","os":["Windows","Linux"],
  "free_bytes":74088185856,"largest_free_bytes":74088185856,
  "partitions":[
    {"index":1,"name":"EFI system partition","type":"esp","fs":"vfat","label":"SYSTEM","bytes":272629760,
     "start":1048576,"os":"","encrypted":false,"mounted":false},
    {"index":3,"name":"Basic data partition","type":"msdata","fs":"ntfs","label":"Windows","bytes":442381172736,
     "start":290455552,"os":"Windows","encrypted":false,"mounted":false}],
  "layouts":{"whole":{"ok":true,"why":null,"need_bytes":18076418560,"have_bytes":1024209543168},
             "alongside":{"ok":true,"why":null,"free_bytes":74088185856,"need_bytes":18075353088,
                          "have_bytes":74088185856}},
  "warnings":[]}]}
```
Every disk is listed, the boot stick too (`boot_disk: true`, both layouts `ok: false`, `why: "boot_disk"`).
`type`: `esp`, `xbootldr`, `msreserved`, `msdata`, `msrecovery`, `linux`, `linux_swap`, `linux_lvm`, `luks`,
`android`, `apple`, `other`, `free`. `fs`: `vfat`, `ntfs`, `exfat`, `ext4`, `btrfs`, `xfs`, `f2fs`, `swap`,
`bitlocker`, `luks`, `erofs`, `` (unknown). `why` codes: `boot_disk`, `mounted`, `read_only`, `too_small`
(whole: the disk is smaller than the layout needs), `no_space` (alongside: so is the largest free extent), `no_gpt`
(alongside needs a GPT disk), `table_full`, `name_clash` (the disk already has Android partitions: use whole),
`busy`. `warnings`: `external` (USB/Thunderbolt disk other than the stick, S13), `encrypted` (BitLocker/LUKS on
the disk: erased with "whole", kept with "alongside").

Fit (S12) is the only size rule: a layout fits when `have_bytes` is at least `need_bytes`. `need_bytes` is what
the layout needs, worked out from the stick's install data: the boot partition, every partition at its size, and
4096 MiB for user data, which then takes all the space that is left. (4096 MiB is what this layout allocates, not
a measured minimum of Android.) For `whole` it also counts the first MiB and the backup partition table, so it is
the smallest disk the layout goes on; `have_bytes` is the disk's size. For `alongside` `have_bytes` is the largest
free extent the install can use, after 1 MiB alignment (the same number as `free_bytes`). `plan` works with the
same numbers, so the list and the plan agree to the byte. Both members are left out when the stick has no readable
install data; nothing is refused for size then, and `plan` answers `no_source`. The same list, with the stick's
`source`: `openbook-install disks`.

## plan (dry run, read-only)
`{"id":4,"cmd":"plan","target":"nvme-SK_hynix_PVC10_AN0BS4F2A","layout":"whole","set_default":true}`
→ `{"id":4,"ok":true,"plan":{...}}`. The target is opened read-only (S5). Optional `"addons":["microg"]` (ANAL-210;
CLI `--addon NAME`): the plan copies each named add-on's catalogued APKs from the stick's `openbook/addons/<name>/`
to the same path on the new boot partition, where `openbook-addons` installs them on the first start. The request
then carries `"addons"`, the operations gain `check_addon` (after `check_source`) and the files list them; without
add-ons the plan is exactly as before. Refused with `no_addon`, or `not_eligible` with `why` `boot_partition_full`.

A layout that does not fit is refused with the numbers of `disks`:
```json
{"id":4,"ok":false,"code":"not_eligible",
 "error":"the disk is too small: OpenBook needs 18076418560 bytes and this disk has 16000000000 bytes",
 "why":"too_small","need_bytes":18076418560,"have_bytes":16000000000}
```
Fields the app uses:
```json
{"schema":"openbook-install-plan/1","plan_sha256":"9f2c...","layout":"whole",
 "target":{"by_id":"nvme-...","model":"SK hynix PVC10","size_bytes":1024209543168,"bus":"nvme"},
 "erases":[{"index":3,"name":"Basic data partition","fs":"ntfs","label":"Windows","os":"Windows","bytes":442381172736}],
 "keeps":[],
 "after":[{"kind":"openbook","bytes":1024209543168,"label":"OpenBook"}],
 "before":[{"kind":"windows","bytes":412000000000,"label":"Windows"},{"kind":"linux","bytes":541000000000,"label":"Linux"},
           {"kind":"efi","bytes":272629760,"label":"EFI"},{"kind":"free","bytes":69000000000,"label":""}],
 "bytes_to_write":1621098496,"estimated_seconds":95,
 "boot":{"entry":"loader/entries/openbook-a.conf","fallback_path":true,"nvram":"planned","boot_order":"first","set_default":true},
 "warnings":[],
 "operations":[{"op":"wipe_table","text":"Erase the partition table (primary, backup and protective MBR)"},
               {"op":"copy","text":"Copy boot_a (64.0 MiB) from the stick to partition 3 at 545259520","bytes":67108864,"sha256":"..."}]}
```
`before`/`after` segment kinds: `windows`, `linux`, `efi`, `openbook`, `other`, `free`. `operations[].text` is
English; "View the plan" shows it in a monospace list. `boot.nvram`: `planned` (efivarfs is mounted: one `Boot####`
"OpenBook" will be created after verification) or `unavailable`. `boot.boot_order`: `first` (with `set_default`, the
user's consent, S11), `last` (without it: OpenBook is in the firmware's boot menu and the system that starts now
stays the default; owner decision 2026-10-17) or `unchanged` (no efivarfs). `warnings` codes: `nvram_unavailable`
(no efivarfs: the whole-disk install boots through the fallback path; alongside needs a firmware boot entry the user
adds), `external`, `encrypted_kept`, `encrypted_erased`;
with a Google apps package: `gapps_uncertified` (always), `privapp_allowlist_not_enforced` (this image does not set
`ro.control_privapp_permissions=enforce`).

**With a Google apps package** (ANAL-211): the request adds `"gapps":"<gapps_sha256 from gapps_check>"` and
`"gapps_confirmed":true` (the user ticked the uncertified-device warning; without it the plan is refused with
`gapps_not_confirmed`). The plan then has `request.gapps`, the operations `check_gapps`, `product` and `vbmeta`,
`vbmeta_a` with `content: "vbmeta_rebuilt"`, `openbook/a/bootconfig.img` with `"sha256": null, "after_product":
true` (its vbmeta digest is known once product is built), and two sections:
```json
"gapps":{"manifest_sha256":"4074e384...","package":{"file":"LiteGapps-x86_64-17.0-....zip","bytes":220000000,
  "sha256":"...","name":"LiteGapps","version":"..."},"files":120,"bytes":612000000,
  "apps":[{"dir":"priv-app/GmsCore","package":"com.google.android.gms","version_name":"...","version_code":0,
           "privileged":true,"native":"x86_64","signer_sha256":"...","signer":"CN=Android, OU=Android, O=Google Inc., ..."}]},
"product":{"partition":"product_a","stick_bytes":292503552,"stick_image_bytes":286937088,"bytes":905969664,
  "image_bytes":899000000,"hashtree_bytes":7090176,"fec_roots":0,"new_inodes":250,"rewritten_directories":5,
  "super_offset_before":830472192,"super_offset":1344274432,"super_metadata_sha256":"...","vbmeta":"unsigned"}
```
A plan without `gapps` is exactly what it was before this step existed.

## apply (writes; S3, S4, S8)
`{"id":5,"cmd":"apply","plan_sha256":"9f2c...","target":"nvme-SK_hynix_PVC10_AN0BS4F2A","confirm":"nvme-SK_hynix_PVC10_AN0BS4F2A","power":{"ac":true,"battery_pct":87}}`

- `confirm` (S3) is the id of the disk the user confirmed. It must equal the target's `by_id` (a leading
  `/dev/disk/by-id/` is ignored). Missing or different: `confirm_mismatch`, and nothing is written.
- The daemon re-computes the plan with the same seeds and refuses with `plan_changed` if it differs: the disk or
  the stick changed since the plan was shown (S4).
- `power` is the app's reading (`battery_pct` null without a battery); it counts when the daemon cannot read the
  supplies itself. S8 depends on the layout. `whole` is never refused for power, with or without a reading; the
  reading is logged. `alongside` is refused with `power` on battery below 50 %, and also when neither the daemon nor
  the app has a reading.

The CLI's unattended install confirms with two parts instead of `confirm`: `--confirm-disk` and the environment
variable `OPENBOOK_INSTALL_ERASE` must both name the target's `/dev/disk/by-id/` path.

A refusal is the request's final message. One that comes from the install process (`plan_changed` after the
re-computation, `power`) also carries `result`, the report with `failed_step` `plan`. Otherwise the daemon streams:
```json
{"id":5,"event":"step","step":"check_source","state":"running"}
{"id":5,"event":"progress","step":"check_source","done":104857600,"total":1584364036,"pct":2.2,"eta_s":88,"all_done":104857600,"all_total":4633294546}
{"id":5,"event":"step","step":"check_source","state":"done"}
{"id":5,"event":"log","line":"12:00:03 verify super: sha256 ok (1409286144 bytes)"}
...
{"id":5,"ok":true,"result":{"ok":true,"verified":true,"failed_step":null,"error":null,
  "boot_entry":"loader/entries/openbook-a.conf","nvram":"created","nvram_entry":"Boot0005","boot_order":"first",
  "nvram_error":null,"fallback_path":true,
  "report":"openbook/logs/install-20261017T120000Z.json","log":"openbook/logs/install-20261017T120000Z.log",
  "seconds":93}}
```
`nvram`: `created` (and `nvram_entry`; `boot_order` = `first`, `last`, or `failed` when the entry exists but
`BootOrder` could not be written, with `nvram_error`), `failed` (no entry; `nvram_error` says why; the
disk is installed and verified all the same), `unavailable` (no efivarfs) or `skipped` (the install did not verify).
Steps, in order: `check_source` (S10: the stick's partitions against its manifest), `prepare_disk` (S4 re-check,
wipe or add the partition table), `boot_images` (boot/init_boot/vendor_boot/vbmeta), `system` (super),
`boot_entry` (ESP/XBOOTLDR files, loader entry, NVRAM entry if possible), `verify` (read back every written
partition, S9), `report`. Step states: `pending`, `running`, `done`, `failed`, `skipped`. `pct` is overall
progress (0–100); `done`/`total` are the running step's own bytes, `all_done`/`all_total` the whole install's. If the client disconnects the install continues; reconnect and send `attach`.

With a package, the report adds `"gapps":{"manifest_sha256":..., "product":"product_a", "product_bytes":...,
"product_sha256":..., "root_digest":..., "super_offset":..., "vbmeta_digest":..., "vbmeta_size":..., "vbmeta":"unsigned"}`.

## gapps_check (ANAL-211)
A Google apps package the user picked (docs/gapps.md section 5). The request line is followed at once by exactly
`bytes` raw bytes, the file itself:
`{"id":10,"cmd":"gapps_check","name":"LiteGapps-....zip","bytes":220000000}` + the file. While it arrives the
daemon sends `{"id":10,"event":"progress","step":"upload","done":...,"total":...}`; no other request is read until
it is complete. The daemon saves it below `/data/misc/openbook_install/gapps/`, checks it and stages what it may
install (the earlier staged package is removed), deletes the upload, and answers:
```json
{"id":10,"ok":true,"gapps_sha256":"4074e384...","gapps":{"schema":"openbook-gapps/1",
  "package":{"file":"...","bytes":220000000,"sha256":"...","layout":"litegapps","payload":"files/files.tar.br",
             "name":"...","version":"...","author":"...","type":"litegapps"},
  "arch":"x86_64","sdk":37,"checked":"2026-10-18T06:00:00Z","bytes":612000000,
  "files":[{"path":"priv-app/GmsCore/GmsCore.apk","kind":"apk","bytes":...,"sha256":"...","stage":"files/00042"}],
  "apps":[{"dir":"priv-app/GmsCore","privileged":true,"apks":[{"path":"...","split":null}],
           "package":"com.google.android.gms","version_code":...,"version_name":"...","min_sdk":...,"target_sdk":...,
           "abis":["x86_64"],"native":"x86_64","requested_permissions":...,"signing_scheme":"v3",
           "signer_sha256":"...","signer":"CN=Android, OU=Android, O=Google Inc., L=Mountain View, ST=California, C=US"}],
  "xml":[{"path":"etc/permissions/privapp-permissions-google.xml","elements":{"privapp-permissions":20}}]},
 "warnings":["multi_abi:com.google.android.gms"]}
```
`gapps` is the install manifest; `gapps_sha256` is the sha256 of its exact bytes and names it in `plan`. It is
also written into the new system as `/product/etc/openbook/gapps-manifest.json`. `warnings`: `multi_abi:<package>`
(an APK also carries libraries for other ABIs, never loaded here), `no_privapp_allowlist` (no `etc/permissions`
file). A refusal is `{"id":10,"ok":false,"code":"refused","error":"3 paths cannot be installed","refused":[{"path":
"framework/com.google.android.maps.jar","rule":"framework","why":"touches the framework (framework libraries)"}],
"refused_more":0}`. Rules: `wrong_arch`, `wrong_sdk`, `outside_product`, `unexpected_path`, `unsafe_path`, `link`,
`special_file`, `framework`, `init`, `selinux`, `native_lib`, `native_abi`, `preopted`, `duplicate`, `too_big`,
`too_many_files`, `empty`, `apk_invalid`, `unsigned`, `platform_uid`, `needs_newer_sdk`, `split_mismatch`,
`duplicate_package`, `xml_root`, `xml_element`, `xml_doctype`, `xml_malformed`. Other failures: `not_a_package`
(not a zip, no `files/files.tar.*`, damaged data), `no_package` (unreadable), `io`. The CLI does the same:
`openbook-install gapps-check --package FILE`, then `plan ... --gapps <sha256>`.

## attach / status
`{"id":6,"cmd":"attach"}` replays the current job's step states, then streams like `apply` until it ends (or
answers at once with the final message if it already ended). `{"id":7,"cmd":"status"}` →
`{"id":7,"ok":true,"job":{"running":true,"pct":42.0,"step":"system","steps":{"check_source":"done",...},"result":null}}`
(`job` is null if no install ran in this boot).

## save_report
`{"id":8,"cmd":"save_report","app":{"components":[{"id":"display","state":"ready","value":"2880 × 1800","detail":""}]}}`
writes what `hwinfo` reports to the stick's EFI partition, as `openbook/logs/hwcheck-live-NNN.json` (the `hw`
object) and `openbook/logs/hwcheck-live-NNN.txt` (the same facts as text) →
`{"id":8,"ok":true,"path":"openbook/logs/hwcheck-live-001.json"}`.

`app` is optional: the app's own readings of what the daemon cannot read on Android, as components with the ids
`display`, `touchpad` and `battery`. The daemon stores it as given, as the saved object's `app` member next to
`schema`, `machine` and `components`, and lists it in the text under its own heading. `bad_request` if `app` is
not an object, or is more than 16384 bytes as JSON.

While an install is running the answer is `busy` and nothing is written: the install saves its own report to the
same partition when it ends, and the two never write to it at the same time. `io` if the stick cannot be written.

## log
`{"id":9,"cmd":"log","tail":200}` → `{"id":9,"ok":true,"lines":["..."]}`: the daemon's log (for "Show details").
