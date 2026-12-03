{
  description = "Offline classic Sudoku for Wayland";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";

  outputs = { nixpkgs, ... }:
    let
      inherit (nixpkgs) lib;
      forLinux = lib.genAttrs [ "x86_64-linux" "aarch64-linux" ];
      project = (lib.importTOML ./pyproject.toml).project;
      appId = "io.github.phagmaier.Sudoku";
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
          meta.mainProgram = "sudoku";
        };
    in {
      packages = forLinux (system: {
        default = packageFor nixpkgs.legacyPackages.${system};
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
        });

      devShells = forLinux (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in {
          default = pkgs.mkShell {
            inputsFrom = [ (packageFor pkgs) ];
            packages = [
              pkgs.glib.bin
              (pkgs.python3.withPackages (ps: [ ps.pygobject3 ]))
            ];
          };
        });
    };
}
