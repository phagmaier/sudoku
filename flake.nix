{
  description = "Offline classic Sudoku for Wayland";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";

  outputs = { nixpkgs, ... }:
    let
      inherit (nixpkgs) lib;
      forLinux = lib.genAttrs [ "x86_64-linux" "aarch64-linux" ];
      project = (lib.importTOML ./pyproject.toml).project;
      appId = "io.github.phagmaier.Sudoku";
      hodokuVersion = "2.6.0";
      hodokuRev = "aff8fd2037c5f1e3195215397481f7f9eace6ee0";
      hodokuRepo = "https://github.com/wyzelli/HoDoKu";
      engineFor = pkgs:
        let
          jar = pkgs.fetchurl {
            url = "${hodokuRepo}/releases/download/${hodokuVersion}/HoDoKu.jar";
            hash = "sha256-Sl8dYjMAUvQSSTBV5RMny9Fu/30capo6IIvUcP6o9P8=";
          };
          source = pkgs.fetchurl {
            url = "https://codeload.github.com/wyzelli/HoDoKu/tar.gz/${hodokuRev}";
            hash = "sha256-/ZgyQS+qfCR6qZjYx3BctGbp4RF9/tRyqR8tcd/DKq8=";
          };
        in pkgs.runCommand "sudoku-hodoku-${hodokuVersion}" {
          nativeBuildInputs = [ pkgs.makeWrapper ];
        } ''
          mkdir -p "$out/share/hodoku" "$out/share/doc/hodoku"
          ${pkgs.jdk21}/bin/javac -cp ${jar} -d "$out/share/hodoku" ${./java}/HodokuWorker.java
          tar -xf ${source} -C "$out/share/doc/hodoku" --strip-components=1 --wildcards \
            '*/COPYING' '*/THIRD-PARTY-NOTICES.md' '*/licenses/*'
          install -m644 ${./java}/HodokuWorker.java "$out/share/doc/hodoku/"
          printf '%s\n' \
            'HoDoKu ${hodokuVersion}: ${hodokuRepo}/tree/${hodokuRev}' \
            'Bundled SukakuExplainer 2025.10.8: https://github.com/1to9only/SukakuExplainer/tree/0da3abf5852c08eb5f79ca087b52b69b795073e3' \
            'HodokuWorker.java (GPL-3.0-only), using JDK 21: javac -cp HoDoKu.jar -d classes HodokuWorker.java' \
            > "$out/share/doc/hodoku/SOURCE"
          makeWrapper ${pkgs.jre}/bin/java "$out/bin/sudoku-hodoku" \
            --add-flags '-Djava.awt.headless=true -Duser.language=en -Duser.country=US -Xms16m -Xmx192m' \
            --add-flags '-Djava.io.tmpdir="$PWD"' \
            --add-flags "-cp $out/share/hodoku:${jar} HodokuWorker"
        '';
      packageFor = pkgs:
        pkgs.python3Packages.buildPythonApplication {
          pname = project.name;
          inherit (project) version;
          pyproject = true;
          src = lib.fileset.toSource {
            root = ./.;
            fileset = lib.fileset.unions [ ./pyproject.toml ./src ];
          };
          build-system = [ pkgs.python3Packages.setuptools ];
          dependencies = [ pkgs.python3Packages.pygobject3 ];
          nativeBuildInputs = [ pkgs.gobject-introspection pkgs.wrapGAppsHook4 ];
          buildInputs = [ pkgs.gtk4 ];
          dontWrapGApps = true;
          preFixup = ''
            makeWrapperArgs+=("''${gappsWrapperArgs[@]}")
            makeWrapperArgs+=(--set SUDOKU_HODOKU "${engineFor pkgs}/bin/sudoku-hodoku")
          '';
          postInstall = ''
            install -Dm644 src/sudoku/sudoku.svg "$out/share/icons/hicolor/scalable/apps/${appId}.svg"
            mkdir -p "$out/share/applications"
            cat > "$out/share/applications/${appId}.desktop" <<EOF
            [Desktop Entry]
            Type=Application
            Name=Sudoku
            Exec=$out/bin/sudoku
            Icon=${appId}
            Terminal=false
            Categories=Game;LogicGame;
            EOF
          '';
          installCheckPhase = ''
            runHook preInstallCheck
            env -u DISPLAY -u WAYLAND_DISPLAY "$out/bin/sudoku-pack" verify
            runHook postInstallCheck
          '';
          meta.mainProgram = "sudoku";
        };
    in {
      packages = forLinux (system: {
        default = packageFor nixpkgs.legacyPackages.${system};
        hodoku = engineFor nixpkgs.legacyPackages.${system};
      });

      checks = forLinux (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          sudoku = packageFor pkgs;
        in {
          launcher = pkgs.runCommand "sudoku-launcher-check" {
            nativeBuildInputs = [ pkgs.desktop-file-utils ];
            env.FONTCONFIG_FILE = pkgs.makeFontsConf { fontDirectories = [ ]; };
          } ''
            export XDG_CACHE_HOME="$TMPDIR/cache"
            desktop-file-validate ${sudoku}/share/applications/${appId}.desktop
            help="$(LC_ALL=C ${sudoku}/bin/sudoku --help)"
            grep -q '^Usage:' <<<"$help"
            touch "$out"
          '';
          pack = pkgs.runCommand "sudoku-pack-check" { } ''
            unset DISPLAY WAYLAND_DISPLAY
            ${sudoku}/bin/sudoku-pack build > rebuilt.json
            cmp rebuilt.json ${./src/sudoku/puzzles/launch.json}
            ${pkgs.python3}/bin/python ${./tests/check_pack_cli.py} \
              ${sudoku}/bin/sudoku-pack ${./src/sudoku/puzzles/launch.json}
            touch "$out"
          '';
        });

      devShells = forLinux (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in {
          default = pkgs.mkShell {
            inputsFrom = [ (packageFor pkgs) ];
            SUDOKU_HODOKU = "${engineFor pkgs}/bin/sudoku-hodoku";
            packages = [
              pkgs.glib.bin
              (pkgs.python3.withPackages (ps: [ ps.pygobject3 ]))
            ];
          };
        });
    };
}
